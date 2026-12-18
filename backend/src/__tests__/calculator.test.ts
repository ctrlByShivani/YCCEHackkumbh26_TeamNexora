import { describe, expect, it } from 'vitest';
import { evaluateMathExpression } from '../tools/Calculator.js';

describe('Calculator tool (Math.js safe evaluator)', () => {
  it('evaluates arithmetic and percentages accurately', () => {
    const arith = evaluateMathExpression('(12 * 5) + 4^2');
    expect(arith.ok).toBe(true);
    expect(arith.numericValue).toBe(76);

    const pct = evaluateMathExpression('15% of 240');
    expect(pct.ok).toBe(true);
    expect(pct.numericValue).toBe(36);
  });

  it('evaluates physics formulas with variable bindings and unit conversions', () => {
    const kinetic = evaluateMathExpression('0.5 * m * v^2', {
      variables: { m: 4, v: 3 },
    });
    expect(kinetic.ok).toBe(true);
    expect(kinetic.numericValue).toBe(18);

    const unit = evaluateMathExpression('108 km/h to m/s');
    expect(unit.ok).toBe(true);
    expect(unit.result).toContain('30');
  });

  it('supports algebraic simplification and symbolic derivatives', () => {
    const simp = evaluateMathExpression('2*x + 3*x + 4', { operation: 'simplify' });
    expect(simp.ok).toBe(true);
    expect(simp.simplified).toContain('5 * x + 4');

    const deriv = evaluateMathExpression('x^3 + 2*x', {
      operation: 'derivative',
      derivativeVariable: 'x',
    });
    expect(deriv.ok).toBe(true);
    expect(deriv.derivative).toContain('3 * x ^ 2 + 2');
  });

  it('rejects arbitrary JS code or restricted syntax characters', () => {
    const r1 = evaluateMathExpression('process.exit(1)');
    expect(r1.ok).toBe(false);

    const r2 = evaluateMathExpression('import("fs")');
    expect(r2.ok).toBe(false);

    const r3 = evaluateMathExpression('(() => 1)()');
    expect(r3.ok).toBe(false);
  });
});
