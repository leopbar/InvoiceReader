import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import DocumentReview, { type FieldLocation } from '../components/DocumentReview';

const data = {
  supplier: { name: 'Acme' },
  invoice_info: { invoice_number: 'NF-1', currency: 'USD' },
  line_items: [{ description: 'Widget', quantity: 2, unit_price: 5, total_price: 10 }],
  totals: { total_amount: 10, discount: 0 },
};
const pages = { document_id: 'd', kind: 'pages' as const, file_type: 'pdf', filename: 'a.pdf', text: null, original_url: '/api/o',
  pages: [{ url: '/p1', width: 100, height: 100 }, { url: '/p2', width: 100, height: 100 }] };
const location = (field: string, page: number): FieldLocation => ({ field, page, source_text: null, box: { x0: 0.1, y0: 0.2, x1: 0.3, y1: 0.25 } });

const review = (over = {}) => render(
  <DocumentReview data={data} locations={[location('invoice_info.invoice_number', 2)]} warnings={[]} document={pages} {...over} />);
const activeBoxes = () => document.querySelectorAll('.pointer-events-none[style*="border: 2px"]');

it('hovering a field marks it on the right page', async () => {
  review();
  expect(activeBoxes()).toHaveLength(0);
  await userEvent.hover(screen.getByText('NF-1'));
  expect(activeBoxes()).toHaveLength(1);
  expect(activeBoxes()[0].parentElement!.querySelector('img')!.getAttribute('src')).toBe('/p2');
  await userEvent.unhover(screen.getByText('NF-1'));
  expect(activeBoxes()).toHaveLength(0);
});

it('marks the value inside a text document', async () => {
  review({ document: { ...pages, kind: 'text', pages: [], text: 'Fatura NF-1 da Acme' }, locations: [{ field: 'invoice_info.invoice_number', page: 1, box: null, source_text: 'NF-1' }] });
  await userEvent.hover(screen.getByText('NF-1', { selector: 'span' }));
  expect(document.querySelector('mark')!.textContent).toBe('NF-1');
});

it('shows the warnings to review', () => {
  review({ warnings: ['The due date is before the invoice date.'] });
  expect(screen.getByText(/Please review \(1\)/)).toBeTruthy();
});

it('zoom stays within its limits', async () => {
  review();
  const zoom = () => (screen.getByRole('combobox') as HTMLSelectElement).value;
  for (let i = 0; i < 8; i++) await userEvent.click(screen.getByTitle('Zoom in'));
  expect(zoom()).toBe('2');
  for (let i = 0; i < 8; i++) await userEvent.click(screen.getByTitle('Zoom out'));
  expect(zoom()).toBe('0.5');
});

it('opens with an almost empty invoice and no document', () => {
  review({ data: {}, locations: [], document: null });
  expect(screen.getByText('Original document not available')).toBeTruthy();
});
