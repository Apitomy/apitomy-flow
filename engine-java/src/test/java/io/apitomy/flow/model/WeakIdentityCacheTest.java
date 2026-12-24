package io.apitomy.flow.model;

import org.junit.jupiter.api.Test;

import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;

/** Tests that computing one owner's value neither blocks other owners nor caches a failure. */
class WeakIdentityCacheTest {

    private final WeakIdentityCache<Object, String> cache = new WeakIdentityCache<>();

    @Test
    void computingOneOwnerDoesNotBlockAnother() throws Exception {
        Object slow = new Object();
        CompletableFuture<Void> started = new CompletableFuture<>();
        CompletableFuture<Void> release = new CompletableFuture<>();
        CompletableFuture<String> slowValue = CompletableFuture.supplyAsync(() -> cache.get(slow, owner -> {
            started.complete(null);
            release.join();
            return "slow";
        }));
        started.get(10, TimeUnit.SECONDS);
        try {
            assertEquals("fast", CompletableFuture.supplyAsync(() -> cache.get(new Object(), owner -> "fast"))
                .get(10, TimeUnit.SECONDS));
        } finally {
            release.complete(null);
        }
        assertEquals("slow", slowValue.get(10, TimeUnit.SECONDS));
        assertEquals("slow", cache.get(slow, owner -> "recomputed"));
    }

    @Test
    void failedComputationIsRetried() {
        Object owner = new Object();
        assertThrows(IllegalStateException.class, () -> cache.get(owner, ignored -> {
            throw new IllegalStateException();
        }));
        assertEquals("value", cache.get(owner, ignored -> "value"));
    }
}
