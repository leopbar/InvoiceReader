import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  test: {
    testTimeout: 20_000,   // slow machines
    environment: 'jsdom',
    execArgv: ['--no-experimental-webstorage'],   // Node's own localStorage would hide the one from jsdom
    setupFiles: './src/tests/setup.ts',
    env: { VITE_API_URL: '' },   // the developer's frontend/.env must not change the results
    restoreMocks: true,
    mockReset: true,
    unstubGlobals: true,
  },
});
