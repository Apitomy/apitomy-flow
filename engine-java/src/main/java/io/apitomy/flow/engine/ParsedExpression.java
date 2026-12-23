package io.apitomy.flow.engine;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * An expression accepted by the grammar of the expression subset shared with the Python engine
 * ({@code apitomy_flow/expressions}) and the browser simulator ({@code elEvaluator.ts}).
 *
 * <p>The whole input is parsed before evaluation, so malformed text in a branch that would never be evaluated is
 * still rejected. Precedence (loosest first): conditional, {@code ||}, {@code &&}, equality, relational,
 * {@code +=}, additive, multiplicative, unary, postfix.
 *
 * <p>{@link #source()} is the Jakarta EL text to evaluate. It is rebuilt from the parsed tokens, and every name and
 * string in it is replaced by a reference ({@code v0}, {@code v1}, ...) into {@link #operands()}, so names and string
 * escapes follow this grammar where Jakarta EL's differ (reserved words, {@code \n}).
 *
 * @param source   the Jakarta EL expression, without delimiters
 * @param operands the values referenced from {@code source}, by position
 */
record ParsedExpression(String source, List<Operand> operands) {

    static final String UNSUPPORTED_MESSAGE =
        "Unsupported expression dialect; compute the value in an action or host code and store it in the context";

    /** Maximum parenthesis/conditional/unary nesting. */
    static final int MAX_DEPTH = 50;

    /** Maximum depth of the parsed tree; long operator chains nest left-deep. */
    static final int MAX_TREE_DEPTH = 200;

    private static final String OPERAND_PREFIX = "v";

    /** A value referenced from the rebuilt source. */
    sealed interface Operand {
    }

    /** A string literal or property name. */
    record Text(String value) implements Operand {
    }

    /** A root name, such as {@code context}; unknown names fail only when evaluated. */
    record Root(String name) implements Operand {
    }

    /** Text outside the subset grammar: malformed, or recognized as unsupported syntax. */
    static final class SyntaxException extends IllegalArgumentException {
        private final ExpressionSyntax syntax;

        private SyntaxException(ExpressionSyntax syntax, String message) {
            super(message);
            this.syntax = syntax;
        }

        /** Whether the text is {@code INVALID} or {@code UNSUPPORTED}. */
        ExpressionSyntax syntax() {
            return syntax;
        }
    }

    /**
     * Parses an expression.
     *
     * @param expression the non-blank expression text
     * @return the accepted expression
     * @throws SyntaxException if the text is malformed or outside the subset
     */
    static ParsedExpression parse(String expression) {
        List<Token> tokens = tokenize(expression);
        new Parser(tokens).parse();
        return rebuild(tokens);
    }

    /** Whether an expression is absent; includes JavaScript whitespace that {@link String#isBlank()} does not. */
    static boolean isBlank(String expression) {
        return expression == null || expression.isBlank() || strip(expression).isEmpty();
    }

    /** Removes surrounding JavaScript whitespace, like the browser's {@code String.trim()}. */
    static String strip(String text) {
        int start = 0;
        int end = text.length();
        while (start < end && isJavaScriptWhitespace(text.charAt(start))) {
            start++;
        }
        while (end > start && isJavaScriptWhitespace(text.charAt(end - 1))) {
            end--;
        }
        return text.substring(start, end);
    }

    /**
     * Looks up the operand a rebuilt name refers to.
     *
     * @param name a name from {@link #source()}
     * @return the operand
     */
    Operand operand(String name) {
        return operands.get(Integer.parseInt(name.substring(OPERAND_PREFIX.length())));
    }

    private static ParsedExpression rebuild(List<Token> tokens) {
        StringBuilder source = new StringBuilder();
        List<Operand> operands = new ArrayList<>();
        boolean member = false;
        for (Token token : tokens) {
            switch (token.type()) {
                case DOT -> { /* written as bracket access with the member name */ }
                case STRING -> reference(source, operands, new Text(token.value()));
                case IDENTIFIER -> {
                    if (member) {
                        source.append("[ ");
                        reference(source, operands, new Text(token.value()));
                        source.append("] ");
                    } else if (KEYWORD_LITERALS.contains(token.value())) {
                        source.append(token.value()).append(' ');
                    } else {
                        reference(source, operands, new Root(token.value()));
                    }
                }
                default -> source.append(token.value()).append(' ');
            }
            member = token.type() == TokenType.DOT;
        }
        return new ParsedExpression(source.toString(), List.copyOf(operands));
    }

    private static void reference(StringBuilder source, List<Operand> operands, Operand operand) {
        source.append(OPERAND_PREFIX).append(operands.size()).append(' ');
        operands.add(operand);
    }

    // -- lexer --------------------------------------------------------------------------------------------

    private enum TokenType { NUMBER, STRING, IDENTIFIER, OPERATOR, LPAREN, RPAREN, LBRACKET, RBRACKET, DOT, EOF }

    /** One token; {@code value} is the source text, or the unescaped text of a string literal. */
    private record Token(TokenType type, String value, int position) {
    }

    private static final Set<String> KEYWORD_LITERALS = Set.of("true", "false", "null");
    private static final Set<String> SYMBOL_OPERATORS = Set.of("==", "!=", "<=", ">=", "&&", "||", "+=");
    private static final Set<String> KEYWORD_OPERATORS = Set.of("and", "or", "not", "eq", "ne", "lt", "gt", "le",
        "ge", "div", "mod", "empty");

    private static List<Token> tokenize(String source) {
        List<Token> tokens = new ArrayList<>();
        int i = 0;
        while (i < source.length()) {
            char ch = source.charAt(i);
            if (ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r') {
                i++;
            } else if (ch == '\'' || ch == '"') {
                i = readString(source, i, tokens);
            } else if (isDigit(ch) || (ch == '.' && isDigit(charAt(source, i + 1)))) {
                i = readNumber(source, i, tokens);
            } else if (isIdentifierStart(ch)) {
                int end = i + 1;
                while (isIdentifierStart(charAt(source, end)) || isDigit(charAt(source, end))) {
                    end++;
                }
                String word = source.substring(i, end);
                tokens.add(new Token(KEYWORD_OPERATORS.contains(word) ? TokenType.OPERATOR : TokenType.IDENTIFIER,
                    word, i));
                i = end;
            } else {
                Token token = symbol(source, i);
                tokens.add(token);
                i += token.value().length();
            }
        }
        tokens.add(new Token(TokenType.EOF, "", source.length()));
        return tokens;
    }

    private static Token symbol(String source, int position) {
        char ch = source.charAt(position);
        TokenType structural = switch (ch) {
            case '(' -> TokenType.LPAREN;
            case ')' -> TokenType.RPAREN;
            case '[' -> TokenType.LBRACKET;
            case ']' -> TokenType.RBRACKET;
            case '.' -> TokenType.DOT;
            default -> null;
        };
        if (structural != null) {
            return new Token(structural, String.valueOf(ch), position);
        }
        String two = source.substring(position, Math.min(position + 2, source.length()));
        if (two.equals("->") || "{};,".indexOf(ch) >= 0 || (ch == '=' && !two.equals("=="))) {
            throw unsupported();
        }
        if (SYMBOL_OPERATORS.contains(two)) {
            return new Token(TokenType.OPERATOR, two, position);
        }
        if ("<>!+-*/%?:".indexOf(ch) >= 0) {
            return new Token(TokenType.OPERATOR, String.valueOf(ch), position);
        }
        if (ch > 0x7F) {
            throw unsupported();
        }
        throw invalid("Unexpected character '" + ch + "' at position " + position);
    }

    private static int readString(String source, int start, List<Token> tokens) {
        char quote = source.charAt(start);
        StringBuilder text = new StringBuilder();
        for (int i = start + 1; i < source.length(); i++) {
            char ch = source.charAt(i);
            if (ch == '\\' && i + 1 < source.length()) {
                char escaped = source.charAt(++i);
                text.append(switch (escaped) {
                    case 'n' -> '\n';
                    case 't' -> '\t';
                    case 'r' -> '\r';
                    default -> escaped;
                });
            } else if (ch == quote) {
                tokens.add(new Token(TokenType.STRING, text.toString(), start));
                return i + 1;
            } else {
                text.append(ch);
            }
        }
        throw invalid("Unterminated string literal at position " + start);
    }

    private static int readNumber(String source, int start, List<Token> tokens) {
        int end = skipDigits(source, start);
        if (charAt(source, end) == '.') {
            end = skipDigits(source, end + 1);
        }
        if (charAt(source, end) == 'e' || charAt(source, end) == 'E') {
            end++;
            if (charAt(source, end) == '+' || charAt(source, end) == '-') {
                end++;
            }
            if (!isDigit(charAt(source, end))) {
                throw invalid("Expected exponent digits at position " + end);
            }
            end = skipDigits(source, end);
        }
        tokens.add(new Token(TokenType.NUMBER, source.substring(start, end), start));
        return end;
    }

    private static int skipDigits(String source, int position) {
        while (isDigit(charAt(source, position))) {
            position++;
        }
        return position;
    }

    private static char charAt(String source, int index) {
        return index < source.length() ? source.charAt(index) : 0;
    }

    private static boolean isDigit(char ch) {
        return ch >= '0' && ch <= '9';
    }

    private static boolean isIdentifierStart(char ch) {
        return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || ch == '_' || ch == '$';
    }

    private static boolean isJavaScriptWhitespace(char ch) {
        return (ch >= '\t' && ch <= '\r') || ch == ' ' || ch == 0xA0 || ch == 0x1680 || (ch >= 0x2000 && ch <= 0x200A)
            || ch == 0x2028 || ch == 0x2029 || ch == 0x202F || ch == 0x205F || ch == 0x3000 || ch == 0xFEFF;
    }

    private static SyntaxException invalid(String message) {
        return new SyntaxException(ExpressionSyntax.INVALID, message);
    }

    private static SyntaxException unsupported() {
        return new SyntaxException(ExpressionSyntax.UNSUPPORTED, UNSUPPORTED_MESSAGE);
    }

    // -- parser -------------------------------------------------------------------------------------------

    /** Full-input recursive-descent recognizer; each rule returns the depth of the tree it matched. */
    private static final class Parser {
        private static final List<Set<String>> LEVELS = List.of(
            Set.of("||", "or"),
            Set.of("&&", "and"),
            Set.of("==", "!=", "eq", "ne"),
            Set.of("<", ">", "<=", ">=", "lt", "gt", "le", "ge"),
            Set.of("+="),
            Set.of("+", "-"),
            Set.of("*", "/", "div", "%", "mod"));
        private static final Set<String> UNARY = Set.of("!", "not", "-", "empty");
        private static final Set<String> QUESTION = Set.of("?");
        private static final Set<String> COLON = Set.of(":");

        private final List<Token> tokens;
        private int position;
        private int nesting;

        private Parser(List<Token> tokens) {
            this.tokens = tokens;
        }

        private void parse() {
            int depth = conditional();
            Token token = peek();
            if (token.type() != TokenType.EOF) {
                if (token.type() == TokenType.OPERATOR && token.value().equals(":")) {
                    throw unsupported();
                }
                throw unexpected(token);
            }
            if (depth > MAX_TREE_DEPTH) {
                throw tooDeep(MAX_TREE_DEPTH);
            }
        }

        private int conditional() {
            if (++nesting > MAX_DEPTH) {
                throw tooDeep(MAX_DEPTH);
            }
            int depth = binary(0);
            if (match(QUESTION)) {
                int yes = conditional();
                if (!match(COLON)) {
                    throw invalid("Expected ':' at position " + peek().position());
                }
                depth = 1 + Math.max(depth, Math.max(yes, conditional()));
            }
            nesting--;
            return depth;
        }

        private int binary(int level) {
            if (level == LEVELS.size()) {
                return unary();
            }
            int depth = binary(level + 1);
            while (match(LEVELS.get(level))) {
                depth = 1 + Math.max(depth, binary(level + 1));
            }
            return depth;
        }

        private int unary() {
            int operators = 0;
            while (match(UNARY)) {
                if (++operators > MAX_DEPTH) {
                    throw tooDeep(MAX_DEPTH);
                }
            }
            return operators + postfix();
        }

        private int postfix() {
            int depth = primary();
            while (true) {
                switch (peek().type()) {
                    case DOT -> {
                        next();
                        Token name = next();
                        if (name.type() != TokenType.IDENTIFIER) {
                            throw invalid("Expected property name after '.' at position " + name.position());
                        }
                        depth++;
                    }
                    case LBRACKET -> {
                        next();
                        depth = 1 + Math.max(depth, conditional());
                        expect(TokenType.RBRACKET, "]");
                    }
                    case LPAREN -> throw unsupported();
                    default -> {
                        return depth;
                    }
                }
            }
        }

        private int primary() {
            Token token = next();
            return switch (token.type()) {
                case NUMBER, STRING, IDENTIFIER -> 1;
                case LPAREN -> {
                    int depth = conditional();
                    expect(TokenType.RPAREN, ")");
                    yield depth;
                }
                case LBRACKET -> throw unsupported();
                default -> throw unexpected(token);
            };
        }

        private Token peek() {
            return tokens.get(position);
        }

        private Token next() {
            Token token = peek();
            if (token.type() != TokenType.EOF) {
                position++;
            }
            return token;
        }

        private boolean match(Set<String> operators) {
            Token token = peek();
            if (token.type() != TokenType.OPERATOR || !operators.contains(token.value())) {
                return false;
            }
            position++;
            return true;
        }

        private void expect(TokenType type, String text) {
            Token token = next();
            if (token.type() != type) {
                throw invalid("Expected '" + text + "' at position " + token.position());
            }
        }

        private static SyntaxException unexpected(Token token) {
            return invalid("Unexpected token '" + token.value() + "' at position " + token.position());
        }

        private static SyntaxException tooDeep(int levels) {
            return invalid("Expression nesting exceeds " + levels + " levels");
        }
    }
}
