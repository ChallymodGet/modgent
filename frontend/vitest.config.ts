import { defineConfig, mergeConfig } from 'vitest/config';
import viteConfig from './vite.config.ts';

export default mergeConfig(
  viteConfig,
  defineConfig({
    server: { fs: { allow: ['.', '../extension'] } },
    test: {
      environment: 'jsdom',
      // Lets Testing Library register its own afterEach cleanup.
      globals: true,
      setupFiles: ['./src/test/setup.ts'],
      css: false,
      // The browser extension has no build or dependencies of its own; its tests run here.
      include: ['src/**/*.test.{ts,tsx}', '../extension/**/*.test.js'],
    },
  })
);
