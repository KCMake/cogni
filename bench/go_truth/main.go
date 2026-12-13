// What is TRUE about a Go file, according to Go's own parser and go/ast.
//
// This is the answer key for StaleBench on Go (bench/stalebench_go.py). It shares no code and
// no parser with Cogni, which reads Go with tree-sitter. Standard library only.
//
// Two ways to run it:
//
//	go_truth -repo DIR -commit SHA -path pkg/file.go    print the facts of one file at a commit
//	go_truth                                            read {"source": "...", "consts": {...}}
//	                                                    per line on stdin, answer one JSON per line
//
// The answer is {"package", "scopes", "claims", "imports", "guards"}:
//   - scopes: qualified name -> list of {facts: {kind: [[...], ...]}, span: [first, last]}
//     ("" is the package level, "T" a type, "F" a function, "T.M" a method)
//   - claims: every fact that can be cited, with the lines that hold it
//   - imports: local name -> import path
//   - guards: every `if cond { exit }`, with the names it reads, and (when "consts" gives the
//     literal value of a package-level name) the condition with those names replaced by values
//
// Facts are compared as token strings: no comments, layout, trailing commas or semicolons, and
// strings, integers and raw-or-quoted tags are reduced to their values. So gofmt changes
// nothing, and a changed value, type, condition or exit does.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"go/ast"
	"go/parser"
	"go/printer"
	"go/scanner"
	"go/token"
	"io"
	"math/big"
	"os"
	"os/exec"
	"sort"
	"strconv"
	"strings"
)

type claim struct {
	Kind  string   `json:"kind"`
	Qual  string   `json:"qual"`
	Fact  []string `json:"fact"`
	Start int      `json:"start"`
	End   int      `json:"end"`
}

type entry struct {
	Facts map[string][][]string `json:"facts"`
	Span  [2]int                `json:"span"`
}

type guard struct {
	Qual     string   `json:"qual"`
	Exit     string   `json:"exit"`
	Cond     string   `json:"cond"`
	Resolved string   `json:"resolved"`
	Refs     []string `json:"refs"`
	Sole     bool     `json:"sole"` // the exit is the only statement of the body
	Start    int      `json:"start"`
	End      int      `json:"end"`
}

type model struct {
	Package string              `json:"package"`
	Scopes  map[string][]*entry `json:"scopes"`
	Claims  []claim             `json:"claims"`
	Imports map[string]string   `json:"imports"`
	Guards  []guard             `json:"guards"`
}

type request struct {
	Source string            `json:"source"`
	Consts map[string]string `json:"consts"`
}

// analyser holds one file.
type analyser struct {
	fset    *token.FileSet
	file    *ast.File
	data    []byte
	consts  map[string]string
	m       *model
	imports map[string]string
}

func (a *analyser) line(p token.Pos) int { return a.fset.Position(p).Line }

func (a *analyser) offset(p token.Pos) int { return a.fset.Position(p).Offset }

// tokens returns the normalised tokens of a source range. Replacements maps a byte offset to
// (end offset, text): the range is replaced by the text.
func (a *analyser) tokens(from, to token.Pos, subs map[int][2]interface{}) []string {
	lo, hi := a.offset(from), a.offset(to)
	if lo < 0 || hi > len(a.data) || lo >= hi {
		return nil
	}
	chunk := a.data[lo:hi]
	fs := token.NewFileSet()
	f := fs.AddFile("", fs.Base(), len(chunk))
	var s scanner.Scanner
	s.Init(f, chunk, nil, 0) // comments are skipped
	var out []string
	pendingComma := false
	skipUntil := -1
	for {
		pos, tok, lit := s.Scan()
		if tok == token.EOF {
			break
		}
		off := f.Offset(pos) + lo
		if off < skipUntil {
			continue
		}
		if sub, ok := subs[off]; ok {
			if pendingComma {
				out = append(out, ",")
				pendingComma = false
			}
			out = append(out, sub[1].(string))
			skipUntil = sub[0].(int)
			continue
		}
		if tok == token.SEMICOLON {
			continue
		}
		if pendingComma {
			pendingComma = false
			if tok != token.RPAREN && tok != token.RBRACK && tok != token.RBRACE {
				out = append(out, ",")
			}
		}
		switch tok {
		case token.COMMA:
			pendingComma = true
		case token.IDENT:
			out = append(out, lit)
		case token.INT:
			out = append(out, normInt(lit))
		case token.FLOAT, token.IMAG:
			out = append(out, strings.ToLower(strings.ReplaceAll(lit, "_", "")))
		case token.CHAR:
			out = append(out, lit)
		case token.STRING:
			if v, err := strconv.Unquote(lit); err == nil {
				out = append(out, strconv.Quote(v))
			} else {
				out = append(out, lit)
			}
		default:
			if lit != "" {
				out = append(out, lit)
			} else {
				out = append(out, tok.String())
			}
		}
	}
	return anyAlias(out)
}

// anyAlias: `interface{}` and `any` are the same type.
func anyAlias(tokens []string) []string {
	out := tokens[:0:0]
	for i := 0; i < len(tokens); i++ {
		if i+2 < len(tokens) && tokens[i] == "interface" && tokens[i+1] == "{" && tokens[i+2] == "}" {
			out = append(out, "any")
			i += 2
			continue
		}
		out = append(out, tokens[i])
	}
	return out
}

func normInt(lit string) string {
	clean := strings.ReplaceAll(lit, "_", "")
	n := new(big.Int)
	if _, ok := n.SetString(clean, 0); ok {
		return n.String()
	}
	return clean
}

func (a *analyser) text(n ast.Node, subs map[int][2]interface{}) string {
	if n == nil {
		return ""
	}
	return strings.Join(a.tokens(n.Pos(), n.End(), subs), " ")
}

func (a *analyser) plain(n ast.Node) string { return a.text(n, nil) }

func (a *analyser) add(scope string, kind string, fact []string, node ast.Node) {
	e := a.m.Scopes[scope]
	if len(e) == 0 {
		return
	}
	last := e[len(e)-1]
	last.Facts[kind] = append(last.Facts[kind], fact)
}

func (a *analyser) open(scope string, node ast.Node) {
	a.m.Scopes[scope] = append(a.m.Scopes[scope], &entry{
		Facts: map[string][][]string{},
		Span:  [2]int{a.line(node.Pos()), a.line(node.End())},
	})
}

func (a *analyser) claim(kind, qual string, fact []string, first, last ast.Node) {
	start, end := a.line(first.Pos()), a.line(last.End())
	if end-start < 80 {
		a.m.Claims = append(a.m.Claims, claim{kind, qual, fact, start, end})
	}
	a.add(qual, kind, fact, first)
}

// ---- the package level ------------------------------------------------------------------

func isSimple(e ast.Expr) bool {
	switch x := e.(type) {
	case *ast.BasicLit:
		return true
	case *ast.Ident:
		return x.Name == "iota" || x.Name == "true" || x.Name == "false" || x.Name == "nil"
	case *ast.UnaryExpr:
		return isSimple(x.X)
	case *ast.ParenExpr:
		return isSimple(x.X)
	case *ast.BinaryExpr:
		return isSimple(x.X) && isSimple(x.Y)
	}
	return false
}

func usesIota(e ast.Expr) bool {
	found := false
	ast.Inspect(e, func(n ast.Node) bool {
		if id, ok := n.(*ast.Ident); ok && id.Name == "iota" {
			found = true
		}
		return !found
	})
	return found
}

func (a *analyser) genDecl(d *ast.GenDecl) {
	switch d.Tok {
	case token.CONST:
		var lastType ast.Expr
		var lastValues []ast.Expr
		for index, spec := range d.Specs {
			vs := spec.(*ast.ValueSpec)
			typ, values := vs.Type, vs.Values
			if len(values) == 0 { // the previous specification repeats, with the next iota
				typ, values = lastType, lastValues
			} else {
				lastType, lastValues = vs.Type, vs.Values
			}
			for i, name := range vs.Names {
				if name.Name == "_" || i >= len(values) {
					continue
				}
				expr := values[i]
				value := a.plain(expr)
				if typ != nil {
					value = a.plain(typ) + " = " + value
				}
				if usesIota(expr) {
					value += " ; iota=" + strconv.Itoa(index)
				}
				if isSimple(expr) {
					a.claim("constant", "", []string{name.Name, value}, vs, vs)
				} else {
					a.add("", "constant", []string{name.Name, value}, vs)
				}
			}
		}
	case token.VAR:
		for _, spec := range d.Specs {
			vs := spec.(*ast.ValueSpec)
			for i, name := range vs.Names {
				if name.Name == "_" || i >= len(vs.Values) || len(vs.Names) != len(vs.Values) {
					continue
				}
				value := a.plain(vs.Values[i])
				if vs.Type != nil {
					value = a.plain(vs.Type) + " = " + value
				}
				if isSimple(vs.Values[i]) {
					a.claim("var", "", []string{name.Name, value}, vs, vs)
				} else {
					a.add("", "var", []string{name.Name, value}, vs)
				}
			}
		}
	case token.TYPE:
		for _, spec := range d.Specs {
			a.typeSpec(spec.(*ast.TypeSpec))
		}
	}
}

func baseName(e ast.Expr) string {
	switch x := e.(type) {
	case *ast.Ident:
		return x.Name
	case *ast.StarExpr:
		return baseName(x.X)
	case *ast.ParenExpr:
		return baseName(x.X)
	case *ast.SelectorExpr:
		return x.Sel.Name
	case *ast.IndexExpr:
		return baseName(x.X)
	case *ast.IndexListExpr:
		return baseName(x.X)
	}
	return ""
}

func (a *analyser) typeSpec(ts *ast.TypeSpec) {
	name := ts.Name.Name
	switch t := ts.Type.(type) {
	case *ast.StructType:
		a.open(name, ts)
		for _, f := range t.Fields.List {
			tag := ""
			if f.Tag != nil {
				if v, err := strconv.Unquote(f.Tag.Value); err == nil {
					tag = v
				} else {
					tag = f.Tag.Value
				}
			}
			typ := a.plain(f.Type)
			if len(f.Names) == 0 { // an embedded type
				a.claim("field", name, []string{baseName(f.Type), typ, tag}, f, f)
				continue
			}
			for _, n := range f.Names {
				a.claim("field", name, []string{n.Name, typ, tag}, f, f)
			}
		}
	case *ast.InterfaceType:
		a.open(name, ts)
		for _, f := range t.Methods.List {
			if ft, ok := f.Type.(*ast.FuncType); ok && len(f.Names) > 0 {
				for _, n := range f.Names {
					a.claim("imethod", name, []string{n.Name, a.plain(ft)}, f, f)
				}
			} else {
				a.claim("embed", name, []string{a.plain(f.Type)}, f, f)
			}
		}
	default:
		a.open(name, ts)
		a.add(name, "alias", []string{a.plain(ts.Type)}, ts)
	}
}

// ---- functions -------------------------------------------------------------------------

func (a *analyser) fields(qual string, list *ast.FieldList, kind string) {
	if list == nil {
		return
	}
	index := 0
	for _, f := range list.List {
		typ := a.plain(f.Type)
		if len(f.Names) == 0 {
			if kind == "param" {
				a.claim("param", qual, []string{"$" + strconv.Itoa(index), typ}, f, f)
			} else {
				a.claim("result", qual, []string{strconv.Itoa(index), "", typ}, f, f)
			}
			index++
			continue
		}
		for _, n := range f.Names {
			if kind == "param" {
				a.claim("param", qual, []string{n.Name, typ}, f, f)
			} else {
				a.claim("result", qual, []string{strconv.Itoa(index), n.Name, typ}, f, f)
			}
			index++
		}
	}
}

func isCall(st ast.Stmt) (string, *ast.CallExpr) {
	es, ok := st.(*ast.ExprStmt)
	if !ok {
		return "", nil
	}
	call, ok := es.X.(*ast.CallExpr)
	if !ok {
		return "", nil
	}
	switch f := call.Fun.(type) {
	case *ast.Ident:
		return f.Name, call
	case *ast.SelectorExpr:
		if x, ok := f.X.(*ast.Ident); ok {
			return x.Name + "." + f.Sel.Name, call
		}
	}
	return "", call
}

var exitCalls = map[string]bool{
	"panic": true, "os.Exit": true,
	"log.Fatal": true, "log.Fatalf": true, "log.Fatalln": true,
	"log.Panic": true, "log.Panicf": true, "log.Panicln": true,
}

func exitOf(st ast.Stmt) bool {
	switch x := st.(type) {
	case *ast.ReturnStmt:
		return true
	case *ast.BranchStmt:
		return x.Tok == token.BREAK || x.Tok == token.CONTINUE || x.Tok == token.GOTO
	}
	name, _ := isCall(st)
	return exitCalls[name]
}

func hasFuncLit(n ast.Node) bool {
	found := false
	ast.Inspect(n, func(x ast.Node) bool {
		if _, ok := x.(*ast.FuncLit); ok {
			found = true
		}
		return !found
	})
	return found
}

// namesRead lists the identifiers of an expression that could be package-level names:
// plain names that no declaration in this file resolves to a local, and `pkg.Name`.
func (a *analyser) namesRead(e ast.Node) (map[int][2]interface{}, []string) {
	refs := []string{}
	spots := map[int]string{}
	ends := map[int]int{}
	ast.Inspect(e, func(n ast.Node) bool {
		switch x := n.(type) {
		case *ast.SelectorExpr:
			if id, ok := x.X.(*ast.Ident); ok && id.Obj == nil {
				if _, imported := a.imports[id.Name]; imported {
					key := id.Name + "." + x.Sel.Name
					refs = append(refs, key)
					spots[a.offset(x.Pos())] = key
					ends[a.offset(x.Pos())] = a.offset(x.End())
				}
			}
			return false
		case *ast.Ident:
			if x.Obj == nil || (x.Obj.Kind == ast.Con && a.topLevel(x.Obj)) {
				refs = append(refs, x.Name)
				spots[a.offset(x.Pos())] = x.Name
				ends[a.offset(x.Pos())] = a.offset(x.End())
			}
		}
		return true
	})
	subs := map[int][2]interface{}{}
	for off, key := range spots {
		if value, ok := a.consts[key]; ok {
			subs[off] = [2]interface{}{ends[off], "[" + value + "]"}
		}
	}
	sort.Strings(refs)
	return subs, refs
}

// topLevel: is the object declared at package level (not inside a function)?
func (a *analyser) topLevel(obj *ast.Object) bool {
	spec, ok := obj.Decl.(*ast.ValueSpec)
	if !ok {
		return false
	}
	for _, d := range a.file.Decls {
		if g, ok := d.(*ast.GenDecl); ok {
			for _, s := range g.Specs {
				if s == spec {
					return true
				}
			}
		}
	}
	return false
}

func (a *analyser) body(qual string, body *ast.BlockStmt) {
	var walk func(n ast.Node) bool
	walk = func(n ast.Node) bool {
		switch x := n.(type) {
		case *ast.FuncLit:
			return false
		case *ast.IfStmt:
			cond := a.plain(x.Cond)
			if x.Init != nil {
				cond = a.plain(x.Init) + " ; " + cond
			}
			subs, refs := a.namesRead(x.Cond)
			resolved := a.text(x.Cond, subs)
			if x.Init != nil {
				resolved = a.plain(x.Init) + " ; " + resolved
			}
			for _, st := range x.Body.List {
				if exitOf(st) {
					exit := a.plain(st)
					a.claim("guard-exit", qual, []string{exit, cond}, st, st)
					a.m.Guards = append(a.m.Guards, guard{
						qual, exit, cond, resolved, refs, len(x.Body.List) == 1,
						a.line(x.Cond.Pos()), a.line(st.End()),
					})
					a.add(qual, "guard-exit-resolved", []string{exit, resolved}, st)
				}
			}
		case *ast.ExprStmt, *ast.AssignStmt, *ast.ReturnStmt, *ast.DeferStmt, *ast.GoStmt:
			st := n.(ast.Stmt)
			if name, _ := isCall(st); exitCalls[name] {
				a.claim("exit", qual, []string{a.plain(st)}, st, st)
			}
			if r, ok := st.(*ast.ReturnStmt); ok && !hasFuncLit(r) {
				a.claim("return", qual, []string{a.plain(r)}, r, r)
			}
			if call := firstCall(st); call != "" && len(call) < 40 {
				last := ast.Node(st)
				if hasFuncLit(st) { // cite the first line: a closure body is separate code
					a.claim("calls", qual, []string{call}, st, headOf(st))
					return true
				}
				a.claim("calls", qual, []string{call}, st, last)
			}
		case *ast.SwitchStmt:
			tag := a.plain(x.Tag)
			if x.Init != nil {
				tag = a.plain(x.Init) + " ; " + tag
			}
			for _, c := range x.Body.List {
				cc := c.(*ast.CaseClause)
				if len(cc.List) == 0 {
					continue
				}
				var vals []string
				for _, e := range cc.List {
					vals = append(vals, a.plain(e))
				}
				a.claim("case", qual, []string{tag, strings.Join(vals, " , ")}, cc, cc.List[len(cc.List)-1])
			}
		case *ast.TypeSwitchStmt:
			tag := a.plain(x.Assign)
			for _, c := range x.Body.List {
				cc := c.(*ast.CaseClause)
				if len(cc.List) == 0 {
					continue
				}
				var vals []string
				for _, e := range cc.List {
					vals = append(vals, a.plain(e))
				}
				a.claim("case", qual, []string{tag, strings.Join(vals, " , ")}, cc, cc.List[len(cc.List)-1])
			}
		}
		return true
	}
	ast.Inspect(body, walk)
}

// headOf: the part of a statement before its first function literal.
func headOf(st ast.Stmt) ast.Node {
	var lit *ast.FuncLit
	ast.Inspect(st, func(n ast.Node) bool {
		if f, ok := n.(*ast.FuncLit); ok && lit == nil {
			lit = f
		}
		return lit == nil
	})
	if lit == nil {
		return st
	}
	return lit.Type
}

func firstCall(st ast.Stmt) string {
	var name string
	ast.Inspect(st, func(n ast.Node) bool {
		if _, ok := n.(*ast.FuncLit); ok {
			return false
		}
		if call, ok := n.(*ast.CallExpr); ok && name == "" {
			switch f := call.Fun.(type) {
			case *ast.Ident:
				name = f.Name
			case *ast.SelectorExpr:
				if x, ok := f.X.(*ast.Ident); ok {
					name = x.Name + "." + f.Sel.Name
				}
			}
			return false
		}
		return name == ""
	})
	return name
}

func (a *analyser) funcDecl(fn *ast.FuncDecl) {
	qual := fn.Name.Name
	if fn.Recv != nil && len(fn.Recv.List) == 1 {
		qual = baseName(fn.Recv.List[0].Type) + "." + qual
	}
	a.open(qual, fn)
	if fn.Recv != nil && len(fn.Recv.List) == 1 {
		a.claim("receiver", qual, []string{a.plain(fn.Recv.List[0].Type)}, fn.Recv, fn.Recv)
	}
	a.fields(qual, fn.Type.Params, "param")
	a.fields(qual, fn.Type.Results, "result")
	if fn.Body != nil {
		a.body(qual, fn.Body)
	}
}

func analyse(source string, consts map[string]string) *model {
	fset := token.NewFileSet()
	file, err := parser.ParseFile(fset, "f.go", source, 0)
	if err != nil || file == nil {
		return nil
	}
	a := &analyser{fset: fset, file: file, data: []byte(source), consts: consts, imports: map[string]string{}}
	a.m = &model{
		Package: file.Name.Name,
		Scopes:  map[string][]*entry{},
		Imports: map[string]string{},
		Claims:  []claim{},
		Guards:  []guard{},
	}
	for _, imp := range file.Imports {
		path, _ := strconv.Unquote(imp.Path.Value)
		name := ""
		if imp.Name != nil {
			name = imp.Name.Name
		} else {
			parts := strings.Split(path, "/")
			name = parts[len(parts)-1]
			if len(parts) > 1 && len(name) > 1 && name[0] == 'v' {
				if _, err := strconv.Atoi(name[1:]); err == nil {
					name = parts[len(parts)-2] // github.com/x/y/v2 is package y
				}
			}
		}
		if name != "_" && name != "." {
			a.imports[name] = path
			a.m.Imports[name] = path
		}
	}
	a.m.Scopes[""] = []*entry{{Facts: map[string][][]string{}, Span: [2]int{1, a.line(file.End())}}}
	for _, decl := range file.Decls {
		switch d := decl.(type) {
		case *ast.GenDecl:
			a.genDecl(d)
		case *ast.FuncDecl:
			a.funcDecl(d)
		}
	}
	return a.m
}

// reprint writes a file back out with a different layout, to test that layout changes nothing.
//
//	raw     go/printer in raw format with 3-space indentation
//	crush   every token separated by one space, new lines only where Go needs them
//	spread  a new line after every token that Go allows one after
func reprint(in *os.File, out *os.File, style string) int {
	data, err := io.ReadAll(in)
	if err != nil {
		return 1
	}
	if style == "raw" {
		fset := token.NewFileSet()
		file, err := parser.ParseFile(fset, "f.go", data, parser.ParseComments)
		if err != nil {
			return 2
		}
		cfg := printer.Config{Mode: printer.RawFormat | printer.UseSpaces, Tabwidth: 3}
		if err := cfg.Fprint(out, fset, file); err != nil {
			return 3
		}
		return 0
	}
	fs := token.NewFileSet()
	f := fs.AddFile("", fs.Base(), len(data))
	var s scanner.Scanner
	s.Init(f, data, nil, 0)
	var buf strings.Builder
	for {
		_, tok, lit := s.Scan()
		if tok == token.EOF {
			break
		}
		if tok == token.SEMICOLON {
			if lit == "\n" {
				buf.WriteString("\n")
			} else {
				buf.WriteString("; ")
			}
			continue
		}
		text := lit
		if text == "" {
			text = tok.String()
		}
		buf.WriteString(text)
		buf.WriteString(" ")
		if style == "spread" && !endsStatement(tok) {
			buf.WriteString("\n")
		}
	}
	_, _ = out.WriteString(buf.String())
	return 0
}

// endsStatement: a new line after this token would end the statement.
func endsStatement(tok token.Token) bool {
	switch tok {
	case token.IDENT, token.INT, token.FLOAT, token.IMAG, token.CHAR, token.STRING,
		token.BREAK, token.CONTINUE, token.FALLTHROUGH, token.RETURN,
		token.INC, token.DEC, token.RPAREN, token.RBRACK, token.RBRACE:
		return true
	}
	return false
}

func gitShow(repo, commit, path string) (string, error) {
	cmd := exec.Command("git", "-C", repo, "show", commit+":"+path)
	var out bytes.Buffer
	cmd.Stdout = &out
	if err := cmd.Run(); err != nil {
		return "", err
	}
	return out.String(), nil
}

func main() {
	repo := flag.String("repo", "", "git repository")
	commit := flag.String("commit", "", "commit")
	path := flag.String("path", "", "file inside the repository")
	reformat := flag.String("reformat", "", "print stdin again with another layout: raw, crush or spread")
	flag.Parse()
	if *reformat != "" {
		os.Exit(reprint(os.Stdin, os.Stdout, *reformat))
	}
	enc := json.NewEncoder(os.Stdout)
	if *repo != "" {
		source, err := gitShow(*repo, *commit, *path)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		_ = enc.Encode(analyse(source, nil))
		return
	}
	in := bufio.NewReaderSize(os.Stdin, 1<<20)
	for {
		line, err := in.ReadBytes('\n')
		if len(line) > 0 {
			var req request
			if json.Unmarshal(line, &req) != nil {
				_ = enc.Encode(nil)
			} else {
				_ = enc.Encode(analyse(req.Source, req.Consts))
			}
		}
		if err != nil {
			return
		}
	}
}
