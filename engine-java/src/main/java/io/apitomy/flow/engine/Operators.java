package io.apitomy.flow.engine;

import tools.jackson.databind.JsonNode;

import java.lang.reflect.Array;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.math.RoundingMode;
import java.util.Collection;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Expression operators. Results have the types Jakarta EL gives them: whole numbers are {@code Long}, or
 * {@code BigInteger} or {@code BigDecimal} when an operand is, and other arithmetic is {@code Double}.
 *
 * <p>Text is read as a number the way the Python engine and the browser read it, where Jakarta EL accepts only a
 * plain integer next to a whole number: surrounding whitespace is ignored, blank text is 0 and {@code "149.95"} can
 * be compared with {@code 100}.
 */
final class Operators {

    private static final Pattern INTEGER = Pattern.compile("[+-]?[0-9]+");
    private static final Pattern DECIMAL =
        Pattern.compile("[+-]?(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?");
    private static final Pattern RADIX = Pattern.compile("0(?:[xX]([0-9a-fA-F]+)|[oO]([0-7]+)|[bB]([01]+))");

    /**
     * Arithmetic on big numbers accepts this many digits before and after the decimal point. It covers every
     * {@code double} and keeps the cost of an operation small.
     */
    static final int MAX_DIGITS = 2000;
    private static final int MAX_BITS = (int) Math.ceil(MAX_DIGITS * Math.log(10) / Math.log(2));

    /** The type an operation on numbers is performed in. */
    private enum Kind { LONG, BIG_INTEGER, DOUBLE, BIG_DECIMAL }

    private Operators() {
    }

    /** Returns the value of a number in an expression: a {@code Long}, or a {@code Double} if it is not whole. */
    static Number numberLiteral(String text) {
        if (INTEGER.matcher(text).matches()) {
            return Long.valueOf(text);
        }
        return Double.valueOf(text);
    }

    static Object unary(String operator, Object value) {
        return switch (operator) {
            case "!" -> !toBoolean(value);
            case "empty" -> isEmpty(value);
            case "-" -> negate(value);
            default -> throw new IllegalArgumentException("Unknown operator " + operator);
        };
    }

    /** Applies a binary operator other than {@code &&} and {@code ||}, which do not always need both operands. */
    static Object binary(String operator, Object left, Object right) {
        return switch (operator) {
            case "==" -> isEqual(left, right);
            case "!=" -> !isEqual(left, right);
            case "<" -> left != right && left != null && right != null && compare(left, right) < 0;
            case ">" -> left != right && left != null && right != null && compare(left, right) > 0;
            case "<=" -> left == right || left != null && right != null && compare(left, right) <= 0;
            case ">=" -> left == right || left != null && right != null && compare(left, right) >= 0;
            case "+=" -> concatenated(left) + concatenated(right);
            case "/" -> divide(left, right);
            case "%" -> remainder(left, right);
            default -> arithmetic(operator, left, right);
        };
    }

    /** Null and blank text are false, and other text is true only if it is "true" in any case. */
    static boolean toBoolean(Object value) {
        return switch (value) {
            case null -> false;
            case Boolean bool -> bool;
            case String text -> Boolean.parseBoolean(text);
            default -> throw cannotRead(value, "boolean");
        };
    }

    private static boolean isEmpty(Object value) {
        return switch (value) {
            case null -> true;
            case String text -> text.isEmpty();
            case Collection<?> items -> items.isEmpty();
            case Map<?, ?> entries -> entries.isEmpty();
            case JsonNode node -> node.isContainer() && node.isEmpty();
            default -> value.getClass().isArray() && Array.getLength(value) == 0;
        };
    }

    // -- comparison ---------------------------------------------------------------------------------------

    private static boolean isEqual(Object left, Object right) {
        if (left == right) {
            return true;
        }
        if (left == null || right == null) {
            return false;
        }
        if (isNumber(left) || isNumber(right)) {
            return compareNumbers(left, right) == 0;
        }
        if (left instanceof Boolean || right instanceof Boolean) {
            return toBoolean(left) == toBoolean(right);
        }
        if (left instanceof Enum<?> constant) {
            return constant == toEnum(right, constant);
        }
        if (right instanceof Enum<?> constant) {
            return constant == toEnum(left, constant);
        }
        if (left instanceof String || right instanceof String) {
            return left.toString().equals(right.toString());
        }
        return left.equals(right);
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static int compare(Object left, Object right) {
        if (isNumber(left) || isNumber(right)) {
            return compareNumbers(left, right);
        }
        if (left instanceof String || right instanceof String) {
            return text(left).compareTo(text(right));
        }
        if (left instanceof Comparable comparable) {
            return comparable.compareTo(right);
        }
        if (right instanceof Comparable comparable) {
            return -comparable.compareTo(left);
        }
        throw new IllegalArgumentException("Cannot compare " + left.getClass().getName() + " with "
            + right.getClass().getName());
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static int compareNumbers(Object left, Object right) {
        Kind kind = commonKind(left, right);
        Number a = comparable(left, kind);
        Number b = comparable(right, kind);
        if (a instanceof BigDecimal decimal && b instanceof Double real) {
            return compareDecimal(decimal, real);
        }
        if (a instanceof Double real && b instanceof BigDecimal decimal) {
            return -compareDecimal(decimal, real);
        }
        return ((Comparable) a).compareTo(b);
    }

    /**
     * Compares by value, ignoring the scale. A double stands for the decimal it prints as, so that 19.99 equals the
     * literal {@code 19.99}, and also for its exact binary value, which arithmetic on big numbers uses. Decimals from
     * one to the other equal it.
     */
    private static int compareDecimal(BigDecimal decimal, double real) {
        if (!Double.isFinite(real)) {
            return Double.compare(0, real);
        }
        int printed = decimal.compareTo(BigDecimal.valueOf(real));
        return printed == decimal.compareTo(new BigDecimal(real)) ? printed : 0;
    }

    /** Converts an operand to a kind for a comparison. A double stays one, without the -0.0 Java orders before 0.0. */
    private static Number comparable(Object value, Kind kind) {
        Number number = read(value, kind);
        return number instanceof Double || number instanceof Float || kind == Kind.DOUBLE
            ? (Number) (number.doubleValue() + 0.0) : convert(number, kind);
    }

    /** The other side of a comparison with an enum constant: text is a constant's name. */
    private static Object toEnum(Object value, Enum<?> constant) {
        if (value instanceof String name) {
            return name.isEmpty() ? null : Enum.valueOf(constant.getDeclaringClass(), name);
        }
        if (constant.getDeclaringClass().isInstance(value)) {
            return value;
        }
        throw cannotRead(value, constant.getDeclaringClass().getName());
    }

    private static String concatenated(Object value) {
        if (value == null) {
            throw new IllegalArgumentException("Cannot concatenate a null value");
        }
        return text(value);
    }

    private static String text(Object value) {
        return value instanceof Enum<?> constant ? constant.name() : value.toString();
    }

    // -- arithmetic ---------------------------------------------------------------------------------------

    private static Number arithmetic(String operator, Object left, Object right) {
        Kind kind = arithmeticKind(left, right);
        Number a = operand(left, kind);
        Number b = operand(right, kind);
        return switch (kind) {
            case BIG_DECIMAL -> {
                BigDecimal x = (BigDecimal) a;
                BigDecimal y = (BigDecimal) b;
                yield switch (operator) {
                    case "+" -> x.add(y);
                    case "-" -> x.subtract(y);
                    default -> x.multiply(y);
                };
            }
            case BIG_INTEGER -> {
                BigInteger x = (BigInteger) a;
                BigInteger y = (BigInteger) b;
                yield switch (operator) {
                    case "+" -> x.add(y);
                    case "-" -> x.subtract(y);
                    default -> x.multiply(y);
                };
            }
            case DOUBLE -> {
                double x = (Double) a;
                double y = (Double) b;
                yield switch (operator) {
                    case "+" -> x + y;
                    case "-" -> x - y;
                    default -> x * y;
                };
            }
            case LONG -> {
                long x = (Long) a;
                long y = (Long) b;
                yield switch (operator) {
                    case "+" -> x + y;
                    case "-" -> x - y;
                    default -> x * y;
                };
            }
        };
    }

    private static Number divide(Object left, Object right) {
        if (left == null && right == null) {
            return 0L;
        }
        Kind kind = arithmeticKind(left, right);
        if (kind == Kind.BIG_DECIMAL || kind == Kind.BIG_INTEGER) {
            BigDecimal dividend = (BigDecimal) operand(left, Kind.BIG_DECIMAL);
            return dividend.divide((BigDecimal) operand(right, Kind.BIG_DECIMAL), RoundingMode.HALF_UP);
        }
        return (Double) convert(left, Kind.DOUBLE) / (Double) convert(right, Kind.DOUBLE);
    }

    private static Number remainder(Object left, Object right) {
        if (left == null && right == null) {
            return 0L;
        }
        Kind kind = commonKind(left, right);
        Number a = operand(left, kind);
        Number b = operand(right, kind);
        return switch (kind) {
            case BIG_DECIMAL, DOUBLE -> a.doubleValue() % b.doubleValue();
            case BIG_INTEGER -> ((BigInteger) a).mod((BigInteger) b);
            case LONG -> (Long) a % (Long) b;
        };
    }

    private static Number negate(Object value) {
        return switch (value) {
            case BigDecimal decimal -> decimal.negate();
            case BigInteger integer -> integer.negate();
            case Integer number -> -number;
            case Short number -> (short) -number;
            case Byte number -> (byte) -number;
            case Float number -> -number;
            case null, default -> {
                Number number = convert(value, kindOf(value, null));
                yield number instanceof Double real ? (Number) (-real) : (Number) (-number.longValue());
            }
        };
    }

    // -- numbers ------------------------------------------------------------------------------------------

    private static boolean isNumber(Object value) {
        return value instanceof Number || value instanceof Character;
    }

    private static Kind kindOf(Object value, Object other) {
        return switch (value) {
            case BigDecimal ignored -> Kind.BIG_DECIMAL;
            case BigInteger ignored -> Kind.BIG_INTEGER;
            case Double ignored -> Kind.DOUBLE;
            case Float ignored -> Kind.DOUBLE;
            case String text -> !(parse(text) instanceof Double) ? Kind.LONG
                : other instanceof BigInteger && isInteger(text) ? Kind.BIG_INTEGER : Kind.DOUBLE;
            case null, default -> Kind.LONG;
        };
    }

    private static Kind commonKind(Object left, Object right) {
        Kind a = kindOf(left, right);
        Kind b = kindOf(right, left);
        return a.compareTo(b) >= 0 ? a : b;
    }

    /** Addition, subtraction, multiplication and division of a big integer and a double keep every digit. */
    private static Kind arithmeticKind(Object left, Object right) {
        Kind a = kindOf(left, right);
        Kind b = kindOf(right, left);
        boolean mixed = a == Kind.BIG_INTEGER && b == Kind.DOUBLE || a == Kind.DOUBLE && b == Kind.BIG_INTEGER;
        return mixed ? Kind.BIG_DECIMAL : a.compareTo(b) >= 0 ? a : b;
    }

    /** Converts an operand of an arithmetic operator, rejecting a big number that is out of range. */
    private static Number operand(Object value, Kind kind) {
        Number number = convert(value, kind);
        boolean accepted = switch (number) {
            case BigDecimal decimal -> Math.abs((long) decimal.scale()) <= MAX_DIGITS
                && decimal.unscaledValue().bitLength() <= MAX_BITS;
            case BigInteger integer -> integer.bitLength() <= MAX_BITS;
            default -> true;
        };
        if (!accepted) {
            throw outOfRange();
        }
        return number;
    }

    /** Converts an operand to a kind at least as wide as its own; {@code null} is 0. */
    private static Number convert(Object value, Kind kind) {
        Number number = read(value, kind);
        return switch (kind) {
            case LONG -> number.longValue();
            case DOUBLE -> number.doubleValue();
            case BIG_INTEGER -> number instanceof BigInteger ? number : BigInteger.valueOf(number.longValue());
            case BIG_DECIMAL -> switch (number) {
                case BigDecimal decimal -> decimal;
                case BigInteger integer -> new BigDecimal(integer);
                case Double real -> new BigDecimal(real);
                case Float real -> new BigDecimal(real.doubleValue());
                default -> number.longValue() == number.doubleValue()
                    ? BigDecimal.valueOf(number.longValue()) : new BigDecimal(number.doubleValue());
            };
        };
    }

    /** Reads an operand as a number, keeping every digit of text next to a big number; {@code null} is 0. */
    private static Number read(Object value, Kind kind) {
        return switch (value) {
            case null -> 0L;
            case Number plain -> plain;
            case Character character -> (long) character;
            case String text -> switch (kind) {
                case BIG_DECIMAL -> DECIMAL.matcher(strip(text)).matches() ? new BigDecimal(digits(text)) : parse(text);
                case BIG_INTEGER -> isInteger(text) ? new BigInteger(digits(text)) : parse(text);
                default -> parse(text);
            };
            default -> throw cannotRead(value, "number");
        };
    }

    /** Reads text as JavaScript's {@code Number()} does: a {@code Long} for a whole number that fits. */
    private static Number parse(String text) {
        String trimmed = strip(text);
        if (trimmed.isEmpty()) {
            return 0L;
        }
        if (INTEGER.matcher(trimmed).matches()) {
            try {
                return Long.valueOf(trimmed);
            } catch (NumberFormatException e) {
                return Double.valueOf(trimmed);
            }
        }
        if (DECIMAL.matcher(trimmed).matches()) {
            return Double.valueOf(trimmed);
        }
        Matcher radix = RADIX.matcher(trimmed);
        if (radix.matches()) {
            digits(trimmed);
            BigInteger value = radix.group(1) != null ? new BigInteger(radix.group(1), 16)
                : radix.group(2) != null ? new BigInteger(radix.group(2), 8) : new BigInteger(radix.group(3), 2);
            return value.bitLength() < Long.SIZE ? (Number) value.longValue() : (Number) value.doubleValue();
        }
        return switch (trimmed) {
            case "Infinity", "+Infinity" -> Double.POSITIVE_INFINITY;
            case "-Infinity" -> Double.NEGATIVE_INFINITY;
            default -> throw new IllegalArgumentException("Cannot read \"" + text + "\" as a number");
        };
    }

    /** Strips text that is read digit by digit, rejecting it if it is too long. */
    private static String digits(String text) {
        String digits = strip(text);
        if (digits.length() > MAX_DIGITS) {
            throw outOfRange();
        }
        return digits;
    }

    private static IllegalArgumentException outOfRange() {
        return new IllegalArgumentException("Number is out of range: more than " + MAX_DIGITS + " digits");
    }

    private static boolean isInteger(String text) {
        return INTEGER.matcher(strip(text)).matches();
    }

    private static String strip(String text) {
        return ParsedExpression.strip(text);
    }

    private static IllegalArgumentException cannotRead(Object value, String type) {
        return new IllegalArgumentException("Cannot read a " + value.getClass().getName() + " as a " + type);
    }
}
