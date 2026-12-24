package io.apitomy.flow.model;

import java.lang.ref.ReferenceQueue;
import java.lang.ref.WeakReference;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Function;
import java.util.function.Supplier;

/**
 * Weak, identity-keyed memoization for immutable owners. Values must never retain their owner.
 * Unlike WeakHashMap this does not hash or compare an entire definition (or opaque config values).
 */
public final class WeakIdentityCache<K, V> {
    private final ReferenceQueue<K> collected = new ReferenceQueue<>();
    private final Map<Key<K>, Entry<V>> entries = new HashMap<>();

    /**
     * Returns the owner's value, computing and publishing it once. Only callers asking for the same owner wait for
     * the computation.
     */
    public V get(K owner, Function<K, V> factory) {
        return entry(owner).get(() -> factory.apply(owner));
    }

    private synchronized Entry<V> entry(K owner) {
        Object expired;
        while ((expired = collected.poll()) != null) entries.remove(expired);
        return entries.computeIfAbsent(new Key<>(owner, collected), ignored -> new Entry<>());
    }

    /** One owner's value; a failed computation leaves it empty, so the next caller tries again. */
    private static final class Entry<V> {
        private V value;

        private synchronized V get(Supplier<V> computation) {
            if (value == null) {
                value = computation.get();
            }
            return value;
        }
    }

    private static final class Key<K> extends WeakReference<K> {
        private final int hash;

        private Key(K owner, ReferenceQueue<K> queue) {
            super(owner, queue);
            hash = System.identityHashCode(owner);
        }

        /** Uses identity hashing without traversing the immutable owner's contents. */
        @Override
        public int hashCode() { return hash; }

        /** Cleared keys only equal themselves, allowing reference-queue eviction. */
        @Override
        public boolean equals(Object other) {
            return this == other || other instanceof Key<?> key && get() != null && get() == key.get();
        }
    }
}
