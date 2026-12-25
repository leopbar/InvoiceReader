import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { Toaster } from 'react-hot-toast';
import { createMemoryRouter, Outlet, RouterProvider } from 'react-router-dom';

/** Renders a page inside a router; other addresses show their own path, so navigation can be asserted. */
export function renderPage(page: ReactElement, path = '/page', at = path) {
  const router = createMemoryRouter([{
    element: <><Toaster /><Outlet /></>,
    children: [{ path, element: page }, { path: '*', element: <p>Other page</p> }],
  }], { initialEntries: [at] });
  render(<RouterProvider router={router} />);
  return router;
}

/** The error axios raises when the API answers with a failure. */
export const apiError = (status: number, detail: string) =>
  Object.assign(new Error(`Request failed with status code ${status}`), { response: { status, data: { detail } } });

export const invoice = (over: Record<string, unknown> = {}) => ({
  id: 'inv-1', invoice_number: 'NF-1', invoice_date: '2026-01-02', currency: 'BRL', status: 'processed',
  total_amount: 1234.5, suppliers: { name: 'Acme' }, ...over,
});
