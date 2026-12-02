// Spot64's UI rules, run by oxlint as a JS plugin (.oxlintrc.json → jsPlugins).

const MESSAGE = 'Do not turn codes into words here: use a name the server sends, or codeWords, codeLabel or '
  + 'skillLabel from src/labels.ts, so every label follows the same rules.';

function underscorePattern(node) {
  if (node?.type !== 'Literal') return false;
  if (node.regex) return node.regex.pattern.includes('_');
  return typeof node.value === 'string' && node.value.includes('_');
}

/** `code.replaceAll('_', ' ')`, `code.replace(/_/g, ' ')` and similar spell a code as words by hand. */
const noCodeWords = {
  meta: { type: 'problem', docs: { description: 'Turn codes into words only in src/labels.ts.' } },
  create(context) {
    return {
      CallExpression(node) {
        const callee = node.callee;
        if (callee.type !== 'MemberExpression' || callee.computed) return;
        if (callee.property.name !== 'replace' && callee.property.name !== 'replaceAll') return;
        if (underscorePattern(node.arguments[0])) context.report({ node, message: MESSAGE });
      },
    };
  },
};

const RAW_ERROR_MESSAGE = 'Show player-friendly wording with ErrorNotice or errorNotice; raw error text belongs in Details.';
const errorName = /^(?:error|err|failure|caught(?:Error)?|cause|e|ex|reason)$|Error$/i;
function propertyName(node) {
  return node?.type === 'MemberExpression' ? (node.computed ? node.property.value : node.property.name) : undefined;
}

function catchParameter(scope) {
  if (scope.type === 'CatchClause') return scope.param;
  if (scope.type === 'ArrowFunctionExpression' || scope.type === 'FunctionExpression') {
    const call = scope.parent;
    if (call?.type === 'CallExpression' && propertyName(call.callee) === 'catch' && call.arguments[0] === scope) return scope.params[0];
  }
  return null;
}

function errorReceiver(node) {
  if (node?.type === 'Identifier') {
    if (errorName.test(node.name)) return true;
    for (let scope = node.parent; scope; scope = scope.parent) {
      const param = catchParameter(scope);
      if (param?.type === 'Identifier' && param.name === node.name) return true;
    }
    return false;
  }
  // A domain record may have a normal `reason` field; only standalone exception
  // identifiers (or actual catch bindings) use that spelling.
  return node?.type === 'MemberExpression' && propertyName(node) !== 'reason' && errorName.test(propertyName(node) ?? '');
}

/** Diagnostic output and error propagation are not player-facing rendering. */
function diagnosticContext(node) {
  for (let child = node, parent = node.parent; parent; child = parent, parent = parent.parent) {
    if (parent.type === 'ThrowStatement') return true;
    if (parent.type === 'NewExpression' && /Error$/.test(parent.callee.name ?? '')) return true;
    if (parent.type === 'CallExpression' && parent.arguments.includes(child)) {
      const receiver = parent.callee.type === 'MemberExpression' ? parent.callee.object : null;
      if (receiver?.type === 'Identifier' && /^(console|logger|log)$/i.test(receiver.name)) return true;
    }
    if (parent.type === 'BinaryExpression' && ['===', '!==', '==', '!=', 'instanceof', 'in'].includes(parent.operator)) return true;
    if (parent.test === child) return true;
  }
  return false;
}

const noRawErrors = {
  meta: { type: 'problem', docs: { description: 'Present errors through the shared wording layer.' } },
  create(context) {
    function report(node) {
      if (!diagnosticContext(node)) context.report({ node, message: RAW_ERROR_MESSAGE });
    }
    return {
      MemberExpression(node) {
        if (propertyName(node) === 'message' && errorReceiver(node.object)) report(node);
      },
      CallExpression(node) {
        const callee = node.callee;
        if ((callee.type === 'Identifier' && callee.name === 'String' && errorReceiver(node.arguments[0]))
          || (propertyName(callee) === 'toString' && errorReceiver(callee.object))) report(node);
      },
      TemplateLiteral(node) {
        if (node.expressions.some(errorReceiver)) report(node);
      },
      BinaryExpression(node) {
        if (node.operator === '+' && (errorReceiver(node.left) || errorReceiver(node.right))) report(node);
      },
    };
  },
};

export default {
  meta: { name: 'spot64-ui' },
  rules: { 'no-code-words': noCodeWords, 'no-raw-errors': noRawErrors },
};
