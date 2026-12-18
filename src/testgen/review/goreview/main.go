// Command goreview statically checks Go test files for tests that cannot catch bugs.
//
// Usage: goreview FILE_test.go...
//
// It prints one JSON object: {"tests": N, "findings": [...]}, where N is the number of Test functions
// found and each finding names a test and a rule it breaks:
//
//	skip          the test calls t.Skip, t.Skipf or t.SkipNow
//	no-assertion  the test never calls t.Error, t.Errorf, t.Fatal, t.Fatalf, t.Fail or t.FailNow,
//	              directly or through a helper in the same files
//	err-nil-only  every assertion sits under an `err == nil` / `err != nil` check, so the test
//	              never looks at the values the code returns
//
// It only parses the files; it never compiles or runs them. Exit status 2 means a file did not parse.
package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"strings"
	"unicode"
	"unicode/utf8"
)

type finding struct {
	File    string `json:"file"`
	Line    int    `json:"line"`
	Test    string `json:"test"`
	Rule    string `json:"rule"`
	Message string `json:"message"`
}

type report struct {
	Tests    int       `json:"tests"`
	Findings []finding `json:"findings"`
}

var (
	assertMethods = map[string]bool{"Error": true, "Errorf": true, "Fatal": true, "Fatalf": true, "Fail": true, "FailNow": true}
	skipMethods   = map[string]bool{"Skip": true, "Skipf": true, "SkipNow": true}
)

func main() {
	fset := token.NewFileSet()
	var files []*ast.File
	for _, path := range os.Args[1:] {
		f, err := parser.ParseFile(fset, path, nil, 0)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(2)
		}
		files = append(files, f)
	}

	helpers := assertHelpers(files)
	out := report{Findings: []finding{}}
	for _, f := range files {
		for _, decl := range f.Decls {
			fn, ok := decl.(*ast.FuncDecl)
			if !ok || fn.Recv != nil || fn.Body == nil || !isTestFunc(fn) {
				continue
			}
			out.Tests++
			out.Findings = append(out.Findings, checkTest(fset, fn, helpers)...)
		}
	}
	if err := json.NewEncoder(os.Stdout).Encode(out); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

// isTestFunc reports whether fn is a test the go tool would run: TestXxx(t *testing.T).
func isTestFunc(fn *ast.FuncDecl) bool {
	name := fn.Name.Name
	if !strings.HasPrefix(name, "Test") {
		return false
	}
	if rest := name[len("Test"):]; rest != "" {
		r, _ := utf8.DecodeRuneInString(rest)
		if unicode.IsLower(r) {
			return false
		}
	}
	params := fn.Type.Params.List
	return len(params) == 1 && len(params[0].Names) <= 1 && isTestingType(params[0].Type)
}

// isTestingType matches *testing.T and testing.TB.
func isTestingType(expr ast.Expr) bool {
	if star, ok := expr.(*ast.StarExpr); ok {
		expr = star.X
	}
	sel, ok := expr.(*ast.SelectorExpr)
	if !ok {
		return false
	}
	pkg, ok := sel.X.(*ast.Ident)
	return ok && pkg.Name == "testing" && (sel.Sel.Name == "T" || sel.Sel.Name == "TB")
}

// testingNames returns the names of all *testing.T / testing.TB parameters declared in node,
// including those of nested function literals such as t.Run callbacks.
func testingNames(node ast.Node) map[string]bool {
	names := map[string]bool{}
	ast.Inspect(node, func(n ast.Node) bool {
		var ft *ast.FuncType
		switch n := n.(type) {
		case *ast.FuncDecl:
			ft = n.Type
		case *ast.FuncLit:
			ft = n.Type
		}
		if ft != nil && ft.Params != nil {
			for _, field := range ft.Params.List {
				if isTestingType(field.Type) {
					for _, id := range field.Names {
						names[id.Name] = true
					}
				}
			}
		}
		return true
	})
	return names
}

// methodCall returns the method name if call is recv.Method(...) with recv one of names.
func methodCall(call *ast.CallExpr, names map[string]bool) (string, bool) {
	sel, ok := call.Fun.(*ast.SelectorExpr)
	if !ok {
		return "", false
	}
	recv, ok := sel.X.(*ast.Ident)
	if !ok || !names[recv.Name] {
		return "", false
	}
	return sel.Sel.Name, true
}

// isAssertion reports whether call fails the test: t.Errorf(...) and friends, or a call to a helper
// that does.
func isAssertion(call *ast.CallExpr, names, helpers map[string]bool) bool {
	if m, ok := methodCall(call, names); ok {
		return assertMethods[m]
	}
	id, ok := call.Fun.(*ast.Ident)
	return ok && helpers[id.Name]
}

// assertHelpers finds package-level functions that take a testing parameter and assert, directly or
// through other helpers, so a test that calls check(t, got, want) counts as asserting.
func assertHelpers(files []*ast.File) map[string]bool {
	var candidates []*ast.FuncDecl
	for _, f := range files {
		for _, decl := range f.Decls {
			fn, ok := decl.(*ast.FuncDecl)
			if ok && fn.Recv == nil && fn.Body != nil && !isTestFunc(fn) && len(testingNames(fn)) > 0 {
				candidates = append(candidates, fn)
			}
		}
	}
	helpers := map[string]bool{}
	for changed := true; changed; {
		changed = false
		for _, fn := range candidates {
			if helpers[fn.Name.Name] {
				continue
			}
			names := testingNames(fn)
			ast.Inspect(fn.Body, func(n ast.Node) bool {
				if call, ok := n.(*ast.CallExpr); ok && isAssertion(call, names, helpers) {
					helpers[fn.Name.Name] = true
					changed = true
				}
				return !helpers[fn.Name.Name]
			})
		}
	}
	return helpers
}

func checkTest(fset *token.FileSet, fn *ast.FuncDecl, helpers map[string]bool) []finding {
	names := testingNames(fn)
	newFinding := func(pos token.Pos, rule, msg string) finding {
		p := fset.Position(pos)
		return finding{File: p.Filename, Line: p.Line, Test: fn.Name.Name, Rule: rule, Message: msg}
	}

	var found []finding
	asserts, errOnly := 0, 0
	walk(fn.Body, func(n ast.Node, stack []ast.Node) {
		call, ok := n.(*ast.CallExpr)
		if !ok {
			return
		}
		if m, ok := methodCall(call, names); ok && skipMethods[m] {
			found = append(found, newFinding(call.Pos(), "skip", "calls t."+m+"; tests must not be skipped"))
		}
		if isAssertion(call, names, helpers) {
			asserts++
			if cond := enclosingCondition(n, stack); cond != nil && isErrNilCheck(cond) {
				errOnly++
			}
		}
	})

	switch {
	case asserts == 0:
		found = append(found, newFinding(fn.Pos(), "no-assertion",
			"has no assertion (t.Error, t.Errorf, t.Fatal, t.Fatalf or t.Fail), so it can never fail"))
	case asserts == errOnly:
		found = append(found, newFinding(fn.Pos(), "err-nil-only",
			"only checks whether err is nil and never checks the returned values"))
	}
	return found
}

// walk calls fn for every node under root, with the chain of its ancestors.
func walk(root ast.Node, fn func(n ast.Node, stack []ast.Node)) {
	ast.Walk(&walker{fn: fn}, root)
}

type walker struct {
	stack []ast.Node
	fn    func(n ast.Node, stack []ast.Node)
}

func (w *walker) Visit(n ast.Node) ast.Visitor {
	if n == nil {
		w.stack = w.stack[:len(w.stack)-1]
		return nil
	}
	w.fn(n, w.stack)
	w.stack = append(w.stack, n)
	return w
}

// enclosingCondition returns the condition of the nearest if statement whose body or else branch
// contains n, or nil if there is none.
func enclosingCondition(n ast.Node, stack []ast.Node) ast.Expr {
	for i := len(stack) - 1; i >= 0; i-- {
		ifs, ok := stack[i].(*ast.IfStmt)
		if !ok {
			continue
		}
		child := n
		if i+1 < len(stack) {
			child = stack[i+1]
		}
		if child == ast.Node(ifs.Body) || (ifs.Else != nil && child == ast.Node(ifs.Else)) {
			return ifs.Cond
		}
	}
	return nil
}

// isErrNilCheck matches `err == nil` and `err != nil`, for any identifier named err or ending in Err.
func isErrNilCheck(cond ast.Expr) bool {
	for {
		paren, ok := cond.(*ast.ParenExpr)
		if !ok {
			break
		}
		cond = paren.X
	}
	bin, ok := cond.(*ast.BinaryExpr)
	if !ok || (bin.Op != token.EQL && bin.Op != token.NEQ) {
		return false
	}
	isNil := func(e ast.Expr) bool { id, ok := e.(*ast.Ident); return ok && id.Name == "nil" }
	isErr := func(e ast.Expr) bool {
		id, ok := e.(*ast.Ident)
		return ok && (id.Name == "err" || strings.HasSuffix(id.Name, "Err"))
	}
	return (isErr(bin.X) && isNil(bin.Y)) || (isNil(bin.X) && isErr(bin.Y))
}
