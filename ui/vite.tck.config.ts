import { builtinModules } from 'node:module';
import { resolve } from 'node:path';
import { defineConfig } from 'vite';

/** Bundles the browser-simulation TCK adapter as a Node ESM executable (`node .tck-dist/adapter.mjs`). */
export default defineConfig({
  build: {
    outDir: '.tck-dist',
    emptyOutDir: true,
    target: 'node20',
    minify: false,
    ssr: resolve(import.meta.dirname, 'tck/adapter.ts'),
    rollupOptions: {
      external: [...builtinModules, ...builtinModules.map(name => `node:${name}`)],
      output: { format: 'es', entryFileNames: 'adapter.mjs' },
    },
  },
  ssr: { noExternal: true },
});
