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

export default {
  meta: { name: 'spot64-ui' },
  rules: { 'no-code-words': noCodeWords },
};
