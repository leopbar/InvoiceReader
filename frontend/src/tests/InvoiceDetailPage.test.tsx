import { act, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import InvoiceDetailPage from '../pages/InvoiceDetailPage';
import { getInvoiceById, getInvoiceDocument } from '../services/api';
import { apiError, invoice, renderPage } from './helpers';

vi.mock('../services/api');
const getMock = vi.mocked(getInvoiceById);
const documentMock = vi.mocked(getInvoiceDocument);

const open = (id = 'inv-1') => renderPage(<InvoiceDetailPage />, '/invoice/:id', `/invoice/${id}`);
const textDocument = (text: string) => ({ document_id: 'd', kind: 'text' as const, file_type: 'txt', filename: 'a.txt', pages: [], text, original_url: null });

it('shows the document beside the data', async () => {
  getMock.mockResolvedValue(invoice({ document_id: 'd', extracted_data: { supplier: { name: 'Acme' } } }));
  documentMock.mockResolvedValue(textDocument('NOTA DA ACME'));
  open();
  expect(await screen.findByText('NOTA DA ACME')).toBeTruthy();
  expect(screen.getByText('Acme')).toBeTruthy();
});

it('shows invoices saved before the document was kept', async () => {
  getMock.mockResolvedValue(invoice({ items: [{ description: 'Serviço', total_price: 10 }], addresses: [{ address_type: 'bill_to', company_name: 'Cliente SA' }] }));
  open();
  expect(await screen.findByText('NF-1')).toBeTruthy();
  expect(screen.getByText(/Cliente SA/)).toBeTruthy();
  expect(screen.getByText(/saved before documents were stored/)).toBeTruthy();
});

it('still shows the data when the document cannot be loaded', async () => {
  getMock.mockResolvedValue(invoice({ document_id: 'd' }));
  documentMock.mockRejectedValue(apiError(404, 'The original document is not available for this invoice.'));
  open();
  expect(await screen.findByText(/not available for this invoice/)).toBeTruthy();
  expect(screen.getByText('NF-1')).toBeTruthy();
});

it('tells a missing invoice from a server failure', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  getMock.mockRejectedValueOnce(apiError(404, 'Invoice not found'));
  const router = open();
  expect(await screen.findByText('Invoice not found')).toBeTruthy();
  getMock.mockRejectedValueOnce(apiError(500, 'x'));
  await act(() => router.navigate('/invoice/other'));
  expect(await screen.findByText('Could not load this invoice')).toBeTruthy();
});

it('does not mix the documents of two invoices', async () => {
  getMock.mockResolvedValueOnce(invoice({ document_id: 'd' })).mockResolvedValueOnce(invoice({ id: 'inv-2', invoice_number: 'NF-2' }));
  documentMock.mockResolvedValue(textDocument('FIRST DOCUMENT'));
  const router = open();
  await screen.findByText('FIRST DOCUMENT');
  await act(() => router.navigate('/invoice/inv-2'));
  expect(await screen.findByText('NF-2')).toBeTruthy();
  expect(screen.queryByText('FIRST DOCUMENT')).toBeNull();
});
