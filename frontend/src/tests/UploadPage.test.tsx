import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import UploadPage from '../pages/UploadPage';
import { saveInvoice, uploadInvoiceStreaming } from '../services/api';
import { renderPage } from './helpers';

vi.mock('../services/api');
const uploadMock = vi.mocked(uploadInvoiceStreaming);
const saveMock = vi.mocked(saveInvoice);

const good = { success: true, data: { supplier: { name: 'Acme' }, line_items: [] } };
const drop = (...names: string[]) => {
  const input = document.querySelector('input[type=file]')!;
  const files = names.map(n => new File(['x'], n, { type: n.endsWith('.txt') ? 'text/plain' : 'application/x-msdownload' }));
  fireEvent.change(input, { target: { files } });
};

beforeEach(() => {
  uploadMock.mockImplementation(async (_f, onStep, onResult) => { onStep('reading', ''); onResult(good); });
  saveMock.mockResolvedValue({ status: 'success', invoice_id: 'inv-9' });
});

it('extracts, saves and links to the review screen', async () => {
  renderPage(<UploadPage />);
  drop('a.txt');
  expect((await screen.findByRole('link', { name: /review side by side/i })).getAttribute('href')).toBe('/invoice/inv-9');
  expect(screen.getByText(/1 of 1 saved/)).toBeTruthy();
  expect(saveMock).toHaveBeenCalledWith(good.data);
});

it.each([
  ['the network drops', async () => { throw new TypeError('Failed to fetch'); }],
  ['the stream ends without an answer', async () => {}],
])('does not stay on "Processing" when %s', async (_name, behaviour) => {
  uploadMock.mockImplementationOnce(behaviour);
  renderPage(<UploadPage />);
  drop('a.txt', 'b.txt');
  expect(await screen.findByText(/1 of 2 saved/)).toBeTruthy();       // the second file still goes through
  expect(screen.getByText('Failed')).toBeTruthy();
  expect(screen.queryByText(/Processing file/)).toBeNull();
});

it('does not celebrate when nothing was saved', async () => {
  uploadMock.mockImplementation(async (_f, _s, _r, onError) => onError('This document does not look like an invoice: x'));
  renderPage(<UploadPage />);
  drop('a.txt');
  expect(await screen.findByText('Not an invoice')).toBeTruthy();
  expect(await screen.findByText(/0 of 1 saved/)).toBeTruthy();
  expect(screen.queryByText('Batch processing complete!')).toBeNull();
});

it('gives the reason when the server cannot read the file', async () => {
  uploadMock.mockImplementation(async (_f, _s, _r, onError) => onError('Could not read file: PDF is password-protected.'));
  renderPage(<UploadPage />);
  drop('a.txt');
  expect(await screen.findByText('PDF is password-protected.')).toBeTruthy();
});

it('a failed save can be retried without extracting again', async () => {
  saveMock.mockRejectedValueOnce(new Error('database down'));
  renderPage(<UploadPage />);
  drop('a.txt');
  await userEvent.click(await screen.findByRole('button', { name: /retry save/i }));
  expect(await screen.findByRole('link', { name: /review side by side/i })).toBeTruthy();
  expect(uploadMock).toHaveBeenCalledOnce();
});

it('says why a file type is refused', async () => {
  renderPage(<UploadPage />);
  drop('virus.exe');
  expect(await screen.findByText(/virus\.exe.*not supported/i)).toBeTruthy();
  expect(uploadMock).not.toHaveBeenCalled();
});

it('blocks leaving the page while a file is processed', async () => {
  let finish = () => {};
  uploadMock.mockImplementation((_f, _s, onResult) => new Promise(resolve => { finish = () => { onResult(good); resolve(); }; }));
  const router = renderPage(<UploadPage />);
  drop('a.txt');
  await screen.findByText(/Processing file 1 of 1/);
  await act(() => router.navigate('/history'));
  expect(router.state.location.pathname).toBe('/page');
  await act(async () => finish());
  await screen.findByText(/1 of 1 saved/);
  await act(() => router.navigate('/history'));
  await waitFor(() => expect(router.state.location.pathname).toBe('/history'));
});
