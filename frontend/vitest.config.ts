import { defineConfig, mergeConfig } from 'vitest/config';
import viteConfig from './vite.config.ts';

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      // Lets Testing Library register its own afterEach cleanup.
      globals: true,
      setupFiles: ['./src/test/setup.ts'],
      css: false,
    },
  })
);
