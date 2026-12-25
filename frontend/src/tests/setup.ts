import { cleanup } from '@testing-library/react';
import { toast } from 'react-hot-toast';
import { afterEach, beforeEach } from 'vitest';

// Not implemented by jsdom
Element.prototype.scrollIntoView = () => {};
window.matchMedia = () => ({ matches: false }) as MediaQueryList;

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  toast.remove();
});
