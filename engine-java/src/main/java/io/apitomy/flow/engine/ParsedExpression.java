package io.apitomy.flow.engine;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Parser for the expression subset shared with the Python engine ({@code apitomy_flow/expressions}) and the browser
 * simulator ({@code elEvaluator.ts}).
 *
 * <p>The whole input is parsed before evaluation, so malformed text in a branch that would never be evaluated is
 * still rejected. Precedence (loosest first): conditional, {@code ||}, {@code &&}, equality, relational,
 * {@code +=}, additive, multiplicative, unary, postfix.
 */
final class ParsedExpression {

    static final String UNSUPPORTED_MESSAGE =
        "Unsupported expression dialect; compute the value in an action or host code and store it in the context";

    /** Maximum parenthesis/conditional/unary nesting. */
    static final int MAX_DEPTH = 50;

    /** Maximum depth of the parsed tree; long operator chains nest left-deep. */
    static final int MAX_TREE_DEPTH = 200;

    private ParsedExpression() {
    }

    /** A node of a parsed expression. Operators are in symbol form: {@code and} is {@code &&}. */
    sealed interface Node {
    }

    /** A string, {@code true}, {@code false} or {@code null}. */
    record Literal(Object value) implements Node {
    }

    /** A number, kept as text because one that is out of range fails only when evaluated. */
    record NumberLiteral(String text) implements Node {
    }

    /** A root name, such as {@code context}; unknown names fail only when evaluated. */
    record Root(String name) implements Node {
    }

    /** Property ({@code base.name}) or index ({@code base[key]}) access. */
    record Access(Node base, Node key) implements Node {
    }

    /** {@code !}, {@code -} or {@code empty}. */
    record Unary(String operator, Node operand) implements Node {
    }

    /** A binary operator. */
    record Binary(String operator, Node left, Node right) implements Node {
    }

    /** {@code condition ? yes : no}. */
    record Conditional(Node condition, Node yes, Node no) implements Node {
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
     * @return the root of the parsed tree
     * @throws SyntaxException if the text is malformed or outside the subset
     */
    static Node parse(String expression) {
        return new Parser(tokenize(expression)).parse();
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

    // -- lexer --------------------------------------------------------------------------------------------

    private enum TokenType { NUMBER, STRING, IDENTIFIER, OPERATOR, LPAREN, RPAREN, LBRACKET, RBRACKET, DOT, EOF }

    /** One token; {@code value} is the source text, or the unescaped text of a string literal. */
    private record Token(TokenType type, String value, int position) {
    }

    private static final Set<String> SYMBOL_OPERATORS = Set.of("==", "!=", "<=", ">=", "&&", "||", "+=");
    /** Word operators and their symbols. */
    private static final Map<String, String> KEYWORD_OPERATORS = Map.ofEntries(Map.entry("and", "&&"),
        Map.entry("or", "||"), Map.entry("not", "!"), Map.entry("eq", "=="), Map.entry("ne", "!="),
        Map.entry("lt", "<"), Map.entry("gt", ">"), Map.entry("le", "<="), Map.entry("ge", ">="),
        Map.entry("div", "/"), Map.entry("mod", "%"), Map.entry("empty", "empty"));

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
                tokens.add(new Token(KEYWORD_OPERATORS.containsKey(word) ? TokenType.OPERATOR : TokenType.IDENTIFIER,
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

    /** A parsed node and the depth of its tree. */
    private record Tree(Node node, int depth) {
    }

    /** Full-input recursive-descent parser. */
    private static final class Parser {
        private static final List<Set<String>> LEVELS = List.of(
            Set.of("||"), Set.of("&&"), Set.of("==", "!="), Set.of("<", ">", "<=", ">="), Set.of("+="),
            Set.of("+", "-"), Set.of("*", "/", "%"));
        private static final Set<String> UNARY = Set.of("!", "-", "empty");
        private static final Set<String> QUESTION = Set.of("?");
        private static final Set<String> COLON = Set.of(":");

        private final List<Token> tokens;
        private int position;
        private int nesting;

        private Parser(List<Token> tokens) {
            this.tokens = tokens;
        }

        private Node parse() {
            Tree tree = conditional();
            Token token = peek();
            if (token.type() != TokenType.EOF) {
                if (token.type() == TokenType.OPERATOR && token.value().equals(":")) {
                    throw unsupported();
                }
                throw unexpected(token);
            }
            if (tree.depth() > MAX_TREE_DEPTH) {
                throw tooDeep(MAX_TREE_DEPTH);
            }
            return tree.node();
        }

        private Tree conditional() {
            if (++nesting > MAX_DEPTH) {
                throw tooDeep(MAX_DEPTH);
            }
            Tree tree = binary(0);
            if (match(QUESTION) != null) {
                Tree yes = conditional();
                if (match(COLON) == null) {
                    throw invalid("Expected ':' at position " + peek().position());
                }
                Tree no = conditional();
                tree = new Tree(new Conditional(tree.node(), yes.node(), no.node()),
                    1 + Math.max(tree.depth(), Math.max(yes.depth(), no.depth())));
            }
            nesting--;
            return tree;
        }

        private Tree binary(int level) {
            if (level == LEVELS.size()) {
                return unary();
            }
            Tree tree = binary(level + 1);
            String operator;
            while ((operator = match(LEVELS.get(level))) != null) {
                Tree right = binary(level + 1);
                tree = new Tree(new Binary(operator, tree.node(), right.node()),
                    1 + Math.max(tree.depth(), right.depth()));
            }
            return tree;
        }

        private Tree unary() {
            Deque<String> operators = new ArrayDeque<>();
            String operator;
            while ((operator = match(UNARY)) != null) {
                operators.push(operator);
                if (operators.size() > MAX_DEPTH) {
                    throw tooDeep(MAX_DEPTH);
                }
            }
            Tree operand = postfix();
            Node node = operand.node();
            for (String innermostFirst : operators) {
                node = new Unary(innermostFirst, node);
            }
            return new Tree(node, operators.size() + operand.depth());
        }

        private Tree postfix() {
            Tree tree = primary();
            while (true) {
                switch (peek().type()) {
                    case DOT -> {
                        next();
                        Token name = next();
                        if (name.type() != TokenType.IDENTIFIER) {
                            throw invalid("Expected property name after '.' at position " + name.position());
                        }
                        tree = new Tree(new Access(tree.node(), new Literal(name.value())), 1 + tree.depth());
                    }
                    case LBRACKET -> {
                        next();
                        Tree key = conditional();
                        tree = new Tree(new Access(tree.node(), key.node()), 1 + Math.max(tree.depth(), key.depth()));
                        expect(TokenType.RBRACKET, "]");
                    }
                    case LPAREN -> throw unsupported();
                    default -> {
                        return tree;
                    }
                }
            }
        }

        private Tree primary() {
            Token token = next();
            return switch (token.type()) {
                case NUMBER -> new Tree(new NumberLiteral(token.value()), 1);
                case STRING -> new Tree(new Literal(token.value()), 1);
                case IDENTIFIER -> new Tree(switch (token.value()) {
                    case "true" -> new Literal(true);
                    case "false" -> new Literal(false);
                    case "null" -> new Literal(null);
                    default -> new Root(token.value());
                }, 1);
                case LPAREN -> {
                    Tree tree = conditional();
                    expect(TokenType.RPAREN, ")");
                    yield tree;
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

        /** Consumes the next token if it is one of the operators, returning its symbol, or {@code null}. */
        private String match(Set<String> operators) {
            Token token = peek();
            String symbol = KEYWORD_OPERATORS.getOrDefault(token.value(), token.value());
            if (token.type() != TokenType.OPERATOR || !operators.contains(symbol)) {
                return null;
            }
            position++;
            return symbol;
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
