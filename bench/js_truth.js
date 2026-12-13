// What is TRUE about a JavaScript file, according to the TypeScript compiler (allowJs).
//
// This is the answer key for StaleBench on JavaScript. It is ts_truth.js (the TypeScript
// key) with JavaScript ScriptKinds and the patterns that JavaScript adds, and it shares no
// code (and no parser) with Cogni, which uses tree-sitter. Reads one JSON request per line,
// {source}, and answers with the facts of every named scope in the file.
//
// What it adds to the TypeScript key:
//   * CommonJS: `module.exports = {...}` / function / class, `exports.x = ...`,
//     `Foo.prototype.m = function () {}` and `obj.m = function () {}` at module level;
//     each is a scope named by the assigned path without `.prototype`
//   * `const {a, b: c} = require("./m")` and `const a = require("./m").a` count as imports
//   * `var` and `let` declarations with UPPER_CASE names count as constants (old code has
//     no `const`)
// Not covered (no claim is made about them): IIFE and UMD wrappers, `Object.assign(proto, ...)`,
// `Foo.prototype = {...}` beyond a plain object scope, dynamic `require`, computed names.

"use strict";
const ts = require("typescript");
const readline = require("readline");

let sf;

const line = (pos) => sf.getLineAndCharacterOfPosition(pos).line + 1;
const span = (node) => [line(node.getStart(sf)), line(node.getEnd())];

function unwrap(node) {
  while (
    node &&
    (ts.isAsExpression(node) ||
      ts.isParenthesizedExpression(node) ||
      ts.isNonNullExpression(node) ||
      ts.isTypeAssertionExpression(node) ||
      (ts.isSatisfiesExpression && ts.isSatisfiesExpression(node)))
  ) {
    node = node.expression;
  }
  return node;
}

function isTypeWrapper(node) {
  return (
    ts.isAsExpression(node) ||
    ts.isNonNullExpression(node) ||
    ts.isTypeAssertionExpression(node) ||
    Boolean(ts.isSatisfiesExpression && ts.isSatisfiesExpression(node))
  );
}

// The tokens of a piece of code: no comments, layout, quote style or trailing commas.
function norm(node) {
  const out = [];
  const visit = (n) => {
    // `x as T`, `x satisfies T`, `x!` and brackets around those are the same value.
    // Other brackets stay: they can change what an expression means.
    if (isTypeWrapper(n)) return visit(n.expression);
    if (ts.isParenthesizedExpression(n) && isTypeWrapper(n.expression)) return visit(n.expression);
    if (n.kind >= ts.SyntaxKind.FirstJSDocNode && n.kind <= ts.SyntaxKind.LastJSDocNode) return;
    if (ts.isStringLiteral(n)) return out.push(JSON.stringify(n.text));
    if (ts.isNumericLiteral(n)) return out.push(n.getText(sf).replace(/_/g, "")); // 10_000
    const kids = n.getChildren(sf);
    if (kids.length === 0) {
      const text = n.getText(sf);
      if (text !== ";" && text !== "") out.push(text);
      return;
    }
    kids.forEach((kid, i) => {
      if (kid.kind === ts.SyntaxKind.CommaToken && i === kids.length - 1) return;
      visit(kid);
    });
  };
  visit(node);
  return out.join(" ");
}

function isLiteral(node) {
  node = unwrap(node);
  if (!node) return false;
  if (ts.isStringLiteralLike(node) || ts.isNumericLiteral(node)) return true;
  const k = node.kind;
  if (
    k === ts.SyntaxKind.TrueKeyword ||
    k === ts.SyntaxKind.FalseKeyword ||
    k === ts.SyntaxKind.NullKeyword ||
    k === ts.SyntaxKind.RegularExpressionLiteral ||
    k === ts.SyntaxKind.BigIntLiteral
  )
    return true;
  if (ts.isPrefixUnaryExpression(node)) return isLiteral(node.operand);
  if (ts.isArrayLiteralExpression(node)) return node.elements.every(isLiteral);
  if (ts.isObjectLiteralExpression(node))
    return node.properties.every((p) => ts.isPropertyAssignment(p) && isLiteral(p.initializer));
  return false;
}

const isFunctionValue = (n) => n && (ts.isArrowFunction(n) || ts.isFunctionExpression(n));
const nameOf = (n) =>
  !n ? "default" : ts.isStringLiteralLike(n) || ts.isIdentifier(n) ? n.text : n.getText(sf);

const isUpper = (name) => /^_*[A-Z][A-Z0-9_]*$/.test(name);

// `a.b.c` for a chain of plain names, else "".
function chain(node) {
  if (!node) return "";
  if (ts.isIdentifier(node)) return node.text;
  if (ts.isPropertyAccessExpression(node)) {
    const owner = chain(node.expression);
    return owner && ts.isIdentifier(node.name) ? `${owner}.${node.name.text}` : "";
  }
  return "";
}

// `Foo.prototype.bar` is the method `Foo.bar`; `Foo.prototype` alone stays as it is.
function withoutPrototype(path) {
  const parts = path.split(".");
  return parts.filter((p, i) => !(p === "prototype" && i > 0 && i < parts.length - 1)).join(".");
}

// The module named by `require("m")`, or null.
function required(node) {
  node = unwrap(node);
  if (
    node &&
    ts.isCallExpression(node) &&
    ts.isIdentifier(node.expression) &&
    node.expression.text === "require" &&
    node.arguments.length === 1 &&
    ts.isStringLiteralLike(node.arguments[0])
  )
    return node.arguments[0].text;
  return null;
}

function analyse(source) {
  // JSX is allowed in .js files, so the JSX script kind is used for everything.
  sf = ts.createSourceFile("f.jsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JSX);
  if (sf.parseDiagnostics && sf.parseDiagnostics.length) return null;

  // No prototype: source names such as "constructor" are ordinary keys here.
  const scopes = Object.create(null); // qualified name -> list of fact sets (a name can be reused)
  const claims = [];
  const imports = Object.create(null);

  const claim = (kind, qual, fact, node, lines) => {
    const [start, end] = lines || span(node);
    if (end - start < 80) claims.push({ kind, qual, fact, start, end });
  };

  function open(qual, node) {
    const entry = { facts: {}, span: span(node) };
    (scopes[qual] = scopes[qual] || []).push(entry);
    return (kind, ...fact) => (entry.facts[kind] = entry.facts[kind] || []).push(fact);
  }

  const join = (parent, name) => (parent ? `${parent}.${name}` : name);
  const root = open("", sf);

  // ---- functions ---------------------------------------------------------

  function fn(parent, name, node, outer) {
    const qual = join(parent, name);
    const add = open(qual, outer);
    if (!node.body) return;
    const named = [];
    for (const p of node.parameters) {
      if (ts.isIdentifier(p.name)) {
        if (p.name.text !== "this") named.push([p.name.text, p.initializer, p]);
      } else if (ts.isObjectBindingPattern(p.name)) {
        for (const e of p.name.elements) {
          const key = e.propertyName || e.name;
          if (!e.dotDotDotToken) named.push([nameOf(key), e.initializer, e]);
        }
      }
    }
    for (const [param, init, at] of named) {
      add("param", param);
      claim("param", qual, [param], at);
      if (!init) continue;
      add("default", param, norm(init));
      const value = unwrap(init);
      if (isLiteral(value)) claim("default", qual, [param, norm(init)], at);
      else if (ts.isIdentifier(value)) {
        add("indirect", param, value.text);
        claim("indirect-default", qual, [param, value.text], at);
      }
    }
    if (ts.isBlock(node.body)) block(node.body.statements, qual, add, true);
    else calls(node.body, qual, add);
  }

  function calls(node, qual, add) {
    const found = [];
    const deep = (n) => {
      if (ts.isFunctionDeclaration(n) || ts.isClassDeclaration(n)) return;
      if (ts.isVariableDeclaration(n) && isFunctionValue(unwrap(n.initializer))) return;
      if (ts.isCallExpression(n)) {
        const callee = norm(n.expression).replace(/ /g, "");
        if (!callee.includes("(")) {
          add("calls", callee);
          found.push(callee);
        }
      }
      ts.forEachChild(n, deep);
    };
    deep(node);
    return found;
  }

  const thrown = (statement) => {
    const e = unwrap(statement.expression);
    if (!e) return null;
    return norm(ts.isNewExpression(e) || ts.isCallExpression(e) ? e.expression : e);
  };

  // Statements that belong to one scope, looking through if/try/loop blocks.
  function block(statements, qual, add, inFunction) {
    for (const s of statements) statement(s, qual, add, inFunction);
  }

  function statement(s, qual, add, inFunction) {
    if (!s) return;
    if (declaration(s, qual, add, inFunction)) return;
    if (ts.isBlock(s)) return block(s.statements, qual, add, inFunction);
    if (inFunction && ts.isThrowStatement(s) && s.expression) {
      const exc = thrown(s);
      add("raises", exc);
      claim("raises", qual, [exc], s);
      calls(s.expression, qual, add);
      return;
    }
    if (ts.isIfStatement(s)) {
      if (inFunction) {
        calls(s.expression, qual, add);
        const then = ts.isBlock(s.thenStatement) ? s.thenStatement.statements : [s.thenStatement];
        for (const inner of then) {
          if (ts.isThrowStatement(inner) && inner.expression) {
            const fact = [thrown(inner), norm(unwrap(s.expression))];
            add("raises-when", ...fact);
            claim("raises-when", qual, fact, inner);
          }
        }
      }
      statement(s.thenStatement, qual, add, inFunction);
      statement(s.elseStatement, qual, add, inFunction);
      return;
    }
    if (ts.isTryStatement(s)) {
      statement(s.tryBlock, qual, add, inFunction);
      if (s.catchClause) statement(s.catchClause.block, qual, add, inFunction);
      statement(s.finallyBlock, qual, add, inFunction);
      return;
    }
    if (ts.isIterationStatement(s, false)) {
      if (inFunction) {
        for (const head of [s.expression, s.initializer, s.condition, s.incrementor])
          if (head) calls(head, qual, add);
      }
      return statement(s.statement, qual, add, inFunction);
    }
    if (ts.isSwitchStatement(s)) {
      if (inFunction) calls(s.expression, qual, add);
      for (const c of s.caseBlock.clauses) block(c.statements, qual, add, inFunction);
      return;
    }
    if (ts.isLabeledStatement(s)) return statement(s.statement, qual, add, inFunction);
    if (inFunction) {
      const found = calls(s, qual, add);
      if (
        found.length &&
        found[0].length < 40 &&
        (ts.isVariableStatement(s) || ts.isExpressionStatement(s) || ts.isReturnStatement(s))
      )
        claim("calls", qual, [found[0]], s);
    }
  }

  // ---- declarations ------------------------------------------------------

  function declaration(s, parent, add, inFunction) {
    if (ts.isFunctionDeclaration(s)) {
      fn(parent, nameOf(s.name), s, s);
      return true;
    }
    if (ts.isClassDeclaration(s)) {
      klass(parent, nameOf(s.name), s, s);
      return true;
    }
    if (ts.isInterfaceDeclaration(s)) {
      const qual = join(parent, s.name.text);
      const own = open(qual, s);
      for (const clause of s.heritageClauses || [])
        for (const t of clause.types) {
          own("base", norm(t));
          claim("base", qual, [norm(t)], t);
        }
      members(qual, own, s.members);
      return true;
    }
    if (ts.isTypeAliasDeclaration(s)) {
      const qual = join(parent, s.name.text);
      const own = open(qual, s);
      if (ts.isTypeLiteralNode(s.type)) members(qual, own, s.type.members);
      return true;
    }
    if (ts.isEnumDeclaration(s)) {
      const qual = join(parent, s.name.text);
      const own = open(qual, s);
      let next = 0;
      for (const m of s.members) {
        let value;
        if (m.initializer) {
          value = norm(m.initializer);
          next = ts.isNumericLiteral(m.initializer) ? Number(m.initializer.text) + 1 : null;
        } else {
          value = next === null ? `after ${value}` : String(next);
          if (next !== null) next += 1;
        }
        own("constant", nameOf(m.name), value);
        claim("constant", qual, [nameOf(m.name), value], m);
      }
      return true;
    }
    if (ts.isModuleDeclaration(s)) {
      const qual = join(parent, nameOf(s.name));
      const own = open(qual, s);
      if (s.body && ts.isModuleBlock(s.body)) block(s.body.statements, qual, own, false);
      return true;
    }
    if (ts.isVariableStatement(s)) {
      const isConst = (s.declarationList.flags & ts.NodeFlags.Const) !== 0;
      let handled = false;
      for (const d of s.declarationList.declarations) {
        if (d.initializer && !inFunction) requireImports(d);
        if (!ts.isIdentifier(d.name) || !d.initializer) continue;
        const name = d.name.text;
        const value = unwrap(d.initializer);
        if (isFunctionValue(value)) {
          fn(parent, name, value, s);
          handled = true;
        } else if (ts.isClassExpression(value)) {
          klass(parent, name, value, s);
          handled = true;
        } else if (!inFunction) {
          if ((isConst || isUpper(name)) && isLiteral(value)) {
            add("constant", name, norm(d.initializer));
            claim("constant", parent, [name, norm(d.initializer)], s);
          }
          if (ts.isObjectLiteralExpression(value)) object(join(parent, name), value, s);
        }
      }
      return handled || !inFunction;
    }
    if (ts.isImportDeclaration(s) && s.importClause && s.importClause.namedBindings) {
      const bound = s.importClause.namedBindings;
      if (ts.isNamedImports(bound))
        for (const e of bound.elements)
          imports[e.name.text] = [s.moduleSpecifier.text, (e.propertyName || e.name).text];
      return true;
    }
    if (ts.isExportDeclaration(s)) {
      if (s.moduleSpecifier && s.exportClause && ts.isNamedExports(s.exportClause))
        for (const e of s.exportClause.elements)
          imports[e.name.text] = [s.moduleSpecifier.text, (e.propertyName || e.name).text];
      return true;
    }
    if (!inFunction && ts.isExpressionStatement(s) && assignment(s, parent, add)) return true;
    if (ts.isExportAssignment(s)) {
      const value = unwrap(s.expression);
      if (isFunctionValue(value)) fn(parent, "default", value, s);
      else if (ts.isObjectLiteralExpression(value)) object(join(parent, "default"), value, s);
      return true;
    }
    return false;
  }

  // const {a, b: c} = require("./m");  const a = require("./m").a;
  function requireImports(d) {
    let init = unwrap(d.initializer);
    let member = null;
    if (init && ts.isPropertyAccessExpression(init) && ts.isIdentifier(init.name)) {
      member = init.name.text;
      init = unwrap(init.expression);
    }
    const spec = required(init);
    if (spec === null) return;
    if (ts.isIdentifier(d.name) && member) imports[d.name.text] = [spec, member];
    else if (ts.isObjectBindingPattern(d.name) && !member)
      for (const e of d.name.elements)
        if (ts.isIdentifier(e.name) && !e.dotDotDotToken)
          imports[e.name.text] = [spec, e.propertyName ? nameOf(e.propertyName) : e.name.text];
  }

  // Module-level `module.exports = ...`, `exports.x = ...`, `Foo.prototype.m = ...`.
  function assignment(s, parent, add) {
    let e = unwrap(s.expression);
    const targets = [];
    while (e && ts.isBinaryExpression(e) && e.operatorToken.kind === ts.SyntaxKind.EqualsToken) {
      targets.push(chain(e.left));
      e = unwrap(e.right);
    }
    if (!e || !targets.length || !targets.every(Boolean)) return false;
    const exported = targets.filter((t) => t === "module.exports" || t === "exports");
    if (targets.length > 1 && exported.length !== targets.length) return false;
    const name = targets.length > 1 ? "module.exports" : withoutPrototype(targets[0]);
    if (isFunctionValue(e)) fn(parent, name, e, s);
    else if (ts.isClassExpression(e)) klass(parent, name, e, s);
    else if (ts.isObjectLiteralExpression(e) && e.properties.length) {
      object(join(parent, name), e, s);
      if (name === "module.exports")
        for (const p of e.properties)
          if (ts.isPropertyAssignment(p) && isLiteral(unwrap(p.initializer)) && isUpper(nameOf(p.name)))
            add("constant", nameOf(p.name), norm(p.initializer)); // readable from other files
    } else if (isLiteral(e)) {
      const attribute = name.replace(/^(module\.)?exports\./, "");
      if (attribute !== name && !attribute.includes(".") && isUpper(attribute)) {
        add("constant", attribute, norm(e)); // readable from other files
        add("constant", name, norm(e));
        claim("constant", parent, [name, norm(e)], s);
      }
    }
    return true;
  }

  function object(qual, node, outer) {
    const add = open(qual, outer);
    for (const p of node.properties) {
      if (ts.isPropertyAssignment(p)) {
        const name = nameOf(p.name);
        const value = unwrap(p.initializer);
        if (isFunctionValue(value)) fn(qual, name, value, p);
        else if (ts.isObjectLiteralExpression(value)) object(join(qual, name), value, p);
        else if (isLiteral(value)) {
          add("constant", name, norm(p.initializer));
          claim("constant", qual, [name, norm(p.initializer)], p);
        }
      } else if (ts.isMethodDeclaration(p)) fn(qual, nameOf(p.name), p, p);
    }
  }

  function members(qual, add, list) {
    for (const m of list) {
      if (ts.isPropertySignature(m) && m.type) {
        const fact = [nameOf(m.name), (m.questionToken ? "? " : "") + norm(m.type)];
        add("field", ...fact);
        claim("field", qual, fact, m);
      } else if (ts.isMethodSignature(m)) {
        add("method", nameOf(m.name));
        const at = line(m.name.getStart(sf));
        claim("method", qual, [nameOf(m.name)], m, [at, at]);
      }
    }
  }

  function klass(parent, name, node, outer) {
    const qual = join(parent, name);
    const add = open(qual, outer);
    for (const clause of node.heritageClauses || []) {
      if (clause.token !== ts.SyntaxKind.ExtendsKeyword) continue;
      for (const t of clause.types) {
        add("base", norm(t.expression));
        claim("base", qual, [norm(t.expression)], t);
      }
    }
    for (const m of node.members) {
      const isMethod =
        ts.isMethodDeclaration(m) ||
        ts.isGetAccessorDeclaration(m) ||
        ts.isSetAccessorDeclaration(m);
      const value = ts.isPropertyDeclaration(m) ? unwrap(m.initializer) : null;
      if (isMethod || isFunctionValue(value)) {
        const method = nameOf(m.name);
        add("method", method);
        const at = line(m.name.getStart(sf));
        claim("method", qual, [method], m, [at, at]);
        fn(qual, method, isMethod ? m : value, m);
      } else if (ts.isConstructorDeclaration(m)) {
        fn(qual, "constructor", m, m);
      } else if (value && isLiteral(value)) {
        const fact = [nameOf(m.name), norm(m.initializer)];
        add("constant", ...fact);
        claim("constant", qual, fact, m);
      }
    }
  }

  block(sf.statements, "", root, false);
  return { scopes, claims, imports };
}

readline.createInterface({ input: process.stdin, terminal: false }).on("line", (request) => {
  const { source } = JSON.parse(request);
  let answer = null;
  try {
    answer = analyse(source);
  } catch (error) {
    process.stderr.write(`ts_truth: ${error.message}\n`);
  }
  process.stdout.write(JSON.stringify(answer) + "\n");
});
