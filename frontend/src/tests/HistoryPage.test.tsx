import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import HistoryPage from '../pages/HistoryPage';
import { deleteInvoices, getInvoices } from '../services/api';
import { invoice, renderPage } from './helpers';

vi.mock('../services/api');
const listMock = vi.mocked(getInvoices);

const show = async (...invoices: any[]) => {
  listMock.mockResolvedValue({ invoices });
  const router = renderPage(<HistoryPage />);
  await screen.findByText('Invoice History');
  return router;
};
const columns = (...ids: string[]) => localStorage.setItem('invoice_table_cols', JSON.stringify(ids));

const downloadCsv = async () => {
  const blobs: Blob[] = [];
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: (b: Blob) => { blobs.push(b); return 'blob:x'; }, revokeObjectURL: () => {} }));
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  await userEvent.click(screen.getByText('Download CSV'));
  return (await blobs[0].text()).replace('\uFEFF', '').split('\n').slice(1);
};

it('lists invoices and opens one', async () => {
  const router = await show(invoice());
  expect(screen.getByText('R$1,234.50')).toBeTruthy();
  await userEvent.click(screen.getByText('NF-1'));
  expect(router.state.location.pathname).toBe('/invoice/inv-1');
});

it('empty list leads to the upload page', async () => {
  const router = await show();
  await userEvent.click(screen.getByText('Upload Now'));
  expect(router.state.location.pathname).toBe('/');
});

it('a failure to load is not shown as an empty history', async () => {
  listMock.mockRejectedValue(new Error('down'));
  renderPage(<HistoryPage />);
  expect(await screen.findByRole('button', { name: /try again/i })).toBeTruthy();
  expect(screen.queryByText('No invoices yet')).toBeNull();
});

it.each(['R$', 'REAIS', ''])('survives the currency "%s" read from a document', async currency => {
  await show(invoice({ currency }));
  expect(screen.getByText(/1,234\.50/)).toBeTruthy();
});

it.each(['{broken', '"text"', 'null', '{}'])('survives the saved column choice %s', async saved => {
  localStorage.setItem('invoice_table_cols', saved);
  await show(invoice());
  expect(screen.getByText('Supplier Name')).toBeTruthy();
});

it('zero is a value, not a blank', async () => {
  columns('discount', 'tax_amount');
  const written = vi.fn().mockResolvedValue(undefined);
  await show(invoice({ discount: 0, tax_amount: null }));
  userEvent.setup();
  vi.spyOn(navigator.clipboard, 'writeText').mockImplementation(written);
  await userEvent.click(screen.getByText('Copy All Visible Data'));
  expect(written.mock.calls[0][0].split('\n')[1].split('\t').sort()).toEqual(['', '0']);
});

it('says so when the clipboard is not available', async () => {
  await show(invoice());
  userEvent.setup();
  vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
  await userEvent.click(screen.getByText('Copy All Visible Data'));
  expect(await screen.findByText(/could not copy/i)).toBeTruthy();
});

it('CSV keeps quotes and commas inside one cell', async () => {
  columns('supplier_name');
  await show(invoice({ suppliers: { name: 'Silva, "Zé" & Cia' } }));
  expect(await downloadCsv()).toEqual(['"Silva, ""Zé"" & Cia"']);
});

it('CSV text cannot run as a spreadsheet formula, and negative amounts stay numbers', async () => {
  columns('supplier_name', 'discount');
  await show(
    invoice({ id: '1', suppliers: { name: '=HYPERLINK("http://evil")' }, discount: -5 }),
    invoice({ id: '2', suppliers: { name: '@SUM(A1)' }, discount: '-5.50' }),
  );
  expect(await downloadCsv()).toEqual([`"'=HYPERLINK(""http://evil"")","-5"`, `"'@SUM(A1)","-5.50"`]);
});

it('deletes only after confirmation', async () => {
  await show(invoice(), invoice({ id: 'inv-2', invoice_number: 'NF-2' }));
  const deleteMock = vi.mocked(deleteInvoices).mockResolvedValue({ status: 'success' });
  await userEvent.click(within(screen.getByText('NF-2').closest('tr')!).getByRole('checkbox'));
  await userEvent.click(screen.getByText('Delete Selected (1)'));
  await userEvent.click(screen.getByText('Cancel'));
  expect(deleteMock).not.toHaveBeenCalled();
  await userEvent.click(screen.getByText('Delete Selected (1)'));
  await userEvent.click(screen.getByText('Yes, Delete'));
  expect(deleteMock).toHaveBeenCalledWith(['inv-2']);
  await waitFor(() => expect(listMock).toHaveBeenCalledTimes(2));
});

it('remembers the chosen columns', async () => {
  await show(invoice({ notes: 'Pago' }));
  await userEvent.click(screen.getByText('Customize Columns'));
  await userEvent.click(screen.getByLabelText('Notes'));
  expect(screen.getByText('Pago')).toBeTruthy();
  expect(JSON.parse(localStorage.getItem('invoice_table_cols')!)).toContain('notes');
});
