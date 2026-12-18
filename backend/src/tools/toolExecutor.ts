import { evaluateMathExpression, CALCULATOR_TOOL_DECLARATION } from './Calculator.js';
import {
  KnowledgeRetrievalService,
  RETRIEVE_KNOWLEDGE_TOOL_DECLARATION,
} from './KnowledgeRetrieval.js';

export interface ToolExecutionResult {
  toolName: string;
  inputSummary: string;
  outputSummary: string;
  grounded?: boolean;
  payload: Record<string, unknown>;
}

export class TutorToolExecutor {
  constructor(private readonly knowledge: KnowledgeRetrievalService) {}

  public getGeminiDeclarations() {
    return [
      {
        name: CALCULATOR_TOOL_DECLARATION.name,
        description: CALCULATOR_TOOL_DECLARATION.description,
        parametersJsonSchema: {
          type: 'object',
          properties: {
            expression: {
              type: 'string',
              description: CALCULATOR_TOOL_DECLARATION.parameters.properties.expression.description,
            },
            operation: {
              type: 'string',
              enum: ['evaluate', 'simplify', 'derivative'],
              description: CALCULATOR_TOOL_DECLARATION.parameters.properties.operation.description,
            },
            derivativeVariable: {
              type: 'string',
              description: CALCULATOR_TOOL_DECLARATION.parameters.properties.derivativeVariable.description,
            },
            variables: {
              type: 'object',
              additionalProperties: { type: 'number' },
              description: CALCULATOR_TOOL_DECLARATION.parameters.properties.variables.description,
            },
          },
          required: ['expression'],
        },
      },
      {
        name: RETRIEVE_KNOWLEDGE_TOOL_DECLARATION.name,
        description: RETRIEVE_KNOWLEDGE_TOOL_DECLARATION.description,
        parametersJsonSchema: {
          type: 'object',
          properties: {
            query: {
              type: 'string',
              description: RETRIEVE_KNOWLEDGE_TOOL_DECLARATION.parameters.properties.query.description,
            },
            subject: {
              type: 'string',
              description: RETRIEVE_KNOWLEDGE_TOOL_DECLARATION.parameters.properties.subject.description,
            },
          },
          required: ['query'],
        },
      },
    ];
  }

  public getOpenAITools() {
    return this.getGeminiDeclarations().map((decl) => ({
      type: 'function' as const,
      function: {
        name: decl.name,
        description: decl.description,
        parameters: decl.parametersJsonSchema,
      },
    }));
  }

  public async execute(
    name: string,
    rawArgs: Record<string, unknown> | string | undefined
  ): Promise<ToolExecutionResult> {
    let args: Record<string, unknown> = {};
    if (typeof rawArgs === 'string') {
      try {
        args = JSON.parse(rawArgs) as Record<string, unknown>;
      } catch {
        args = {};
      }
    } else if (rawArgs && typeof rawArgs === 'object') {
      args = rawArgs;
    }

    if (name === CALCULATOR_TOOL_DECLARATION.name) {
      const expression = String(args.expression ?? '');
      const operation =
        args.operation === 'simplify' || args.operation === 'derivative'
          ? args.operation
          : 'evaluate';
      const derivativeVariable =
        typeof args.derivativeVariable === 'string' ? args.derivativeVariable : undefined;
      const variables =
        args.variables && typeof args.variables === 'object'
          ? (args.variables as Record<string, number>)
          : undefined;

      const calc = evaluateMathExpression(expression, {
        operation,
        derivativeVariable,
        variables,
      });

      return {
        toolName: name,
        inputSummary: expression,
        outputSummary: calc.ok ? `${calc.result}` : `Error: ${calc.error}`,
        grounded: calc.ok,
        payload: calc as unknown as Record<string, unknown>,
      };
    }

    if (name === RETRIEVE_KNOWLEDGE_TOOL_DECLARATION.name) {
      const query = String(args.query ?? '');
      const subject = typeof args.subject === 'string' ? args.subject : undefined;
      const retrieved = await this.knowledge.retrieve(query, { subject, topK: 3 });

      return {
        toolName: name,
        inputSummary: query,
        outputSummary: retrieved.grounded
          ? `${retrieved.matches.length} verified match(es) via ${retrieved.method}`
          : 'No local curriculum match; using general knowledge',
        grounded: retrieved.grounded,
        payload: retrieved as unknown as Record<string, unknown>,
      };
    }

    return {
      toolName: name,
      inputSummary: JSON.stringify(args),
      outputSummary: `Unknown tool: ${name}`,
      grounded: false,
      payload: { ok: false, error: `Unknown tool: ${name}` },
    };
  }
}
