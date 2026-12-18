import { create, all } from 'mathjs';

// Restricted mathjs instance — no eval/import/createUnit overrides from arbitrary code
// BigNumber arithmetic avoids silently rounding integer answers through IEEE-754.
const math = create(all, { number: 'BigNumber', precision: 64 });

// Disable arbitrary module/unit mutators on mathjs scope (keep internal AST helpers like resolve)
math.import(
  {
    createUnit: () => {
      throw new Error('Function "createUnit" is disabled for security.');
    },
    reviver: () => {
      throw new Error('Function "reviver" is disabled for security.');
    },
    import: () => {
      throw new Error('Function "import" is disabled for security.');
    },
  },
  { override: true }
);

export interface CalculationResult {
  ok: boolean;
  expression: string;
  result?: string;
  numericValue?: number;
  simplified?: string;
  derivative?: string;
  error?: string;
}

const MAX_EXPRESSION_LENGTH = 400;

function sanitizeVariables(variables?: Record<string, number>): Record<string, number> {
  const clean: Record<string, number> = {};
  if (!variables) return clean;
  for (const [k, v] of Object.entries(variables)) {
    if (/^[a-zA-Z_][a-zA-Z0-9_]{0,24}$/.test(k) && typeof v === 'number' && Number.isFinite(v)) {
      clean[k] = v;
    }
  }
  return clean;
}

export function evaluateMathExpression(
  expression: string,
  options: {
    variables?: Record<string, number>;
    operation?: 'evaluate' | 'simplify' | 'derivative';
    derivativeVariable?: string;
  } = {}
): CalculationResult {
  const expr = (expression ?? '').trim();
  if (!expr) {
    return { ok: false, expression: expr, error: 'Expression cannot be empty.' };
  }
  if (expr.length > MAX_EXPRESSION_LENGTH) {
    return { ok: false, expression: expr, error: 'Expression exceeds maximum allowed length.' };
  }
  if (/[\[\]{};\\$`]/.test(expr)) {
    return { ok: false, expression: expr, error: 'Unsupported syntax characters in mathematical expression.' };
  }

  const op = options.operation ?? 'evaluate';

  try {
    if (op === 'simplify') {
      const simplified = math.simplify(expr).toString();
      return { ok: true, expression: expr, result: simplified, simplified };
    }

    if (op === 'derivative') {
      const variable = options.derivativeVariable && /^[a-zA-Z_][a-zA-Z0-9_]{0,16}$/.test(options.derivativeVariable)
        ? options.derivativeVariable
        : 'x';
      const deriv = math.derivative(expr, variable).toString();
      return { ok: true, expression: expr, result: deriv, derivative: deriv };
    }

    const scope = sanitizeVariables(options.variables);
    // Support percentage shorthand like "15% of 240" or "20%"
    const normalizedExpr = expr
      .replace(/(\d+(?:\.\d+)?)\s*%\s+of\s+/gi, '($1 / 100) * ')
      .replace(/(\d+(?:\.\d+)?)\s*%/g, '($1 / 100)');

    const compiled = math.compile(normalizedExpr);
    const evaluated = compiled.evaluate(scope);

    let formatted: string;
    let numericValue: number | undefined;

    if (typeof evaluated === 'number') {
      if (!Number.isFinite(evaluated)) {
        return { ok: false, expression: expr, error: 'Result is infinite or undefined (NaN).' };
      }
      numericValue = evaluated;
      formatted = math.format(evaluated, { precision: 12 });
    } else if (math.isBigNumber(evaluated)) {
      formatted = evaluated.toFixed();
      const asNumber = evaluated.toNumber();
      if (Number.isFinite(asNumber) && (!Number.isInteger(asNumber) || Number.isSafeInteger(asNumber))) {
        numericValue = asNumber;
      }
    } else if (typeof evaluated === 'bigint' || typeof evaluated === 'boolean') {
      formatted = String(evaluated);
    } else if (evaluated && typeof evaluated.toString === 'function') {
      formatted = evaluated.toString();
    } else {
      formatted = String(evaluated);
    }

    return {
      ok: true,
      expression: expr,
      result: formatted,
      numericValue,
    };
  } catch (err) {
    return {
      ok: false,
      expression: expr,
      error: err instanceof Error ? err.message : 'Failed to evaluate expression.',
    };
  }
}

export const CALCULATOR_TOOL_DECLARATION = {
  name: 'calculate_math',
  description:
    'Safely evaluate arithmetic, percentages, unit conversions, algebraic formulas, simplifications, or symbolic derivatives using Math.js. Always use this before giving numerical answers to mathematical or physics calculations.',
  parameters: {
    type: 'OBJECT',
    properties: {
      expression: {
        type: 'STRING',
        description:
          'Mathematical expression or unit conversion, e.g. "(9.8 * 5^2) / 2", "15% of 240", "100 km/h to m/s", "sqrt(144) + 3^2".',
      },
      operation: {
        type: 'STRING',
        enum: ['evaluate', 'simplify', 'derivative'],
        description: 'Operation to perform (defaults to evaluate).',
      },
      derivativeVariable: {
        type: 'STRING',
        description: 'Variable name when operation is derivative (e.g. "x").',
      },
      variables: {
        type: 'OBJECT',
        description: 'Optional numeric variable bindings (e.g. {"m": 5, "a": 2}).',
      },
    },
    required: ['expression'],
  },
} as const;
