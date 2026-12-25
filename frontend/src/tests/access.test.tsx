/** Login, admin-only pages and the settings form. */
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import App from '../App';
import * as api from '../services/api';
import { endSession, startSession } from '../services/session';
import { apiError } from './helpers';

vi.mock('../services/api');
const mocked = vi.mocked(api);

const admin: api.User = { id: '1', email: 'admin@example.test', role: 'admin', created_at: '2026-01-01T00:00:00Z' };
const regular: api.User = { ...admin, id: '2', email: 'user@example.test', role: 'user' };
const settings: api.LLMSettings = { model: 'claude-opus-5-5', effort: 'medium', fallback_model: 'claude-sonnet-5-5', api_key_set: true, api_key_hint: '...1234', api_key_source: 'database' };

const openAs = async (user: api.User, page?: string) => {
  startSession('t');
  mocked.getMe.mockResolvedValue(user);
  render(<App />);
  await screen.findByText(user.email, { selector: 'nav span' });
  if (page) await userEvent.click(screen.getByRole('link', { name: page }));
};

beforeEach(() => {
  mocked.getInvoices.mockResolvedValue({ invoices: [] });
  mocked.getUsers.mockResolvedValue([admin, regular]);
  mocked.getLLMSettings.mockResolvedValue({
    settings, effort_levels: ['low', 'medium', 'high'],
    models: [{ id: 'claude-opus-5-5', label: 'Opus', description: '' }, { id: 'claude-sonnet-5-5', label: 'Sonnet', description: '' }],
  });
});

const signIn = async () => {
  await userEvent.type(document.querySelector('input[type=email]')!, 'user@example.test');
  await userEvent.type(document.querySelector('input[type=password]')!, 'pw');
  await userEvent.click(screen.getByRole('button', { name: 'Sign In' }));
};

it('login shows the reason of a refusal, then lets the user in', async () => {
  mocked.login.mockRejectedValueOnce(apiError(401, 'Invalid email or password.')).mockResolvedValueOnce(regular);
  render(<App />);
  await signIn();
  expect(await screen.findByText('Invalid email or password.')).toBeTruthy();
  await userEvent.click(screen.getByRole('button', { name: 'Sign In' }));
  expect(await screen.findByText('Upload Invoices')).toBeTruthy();
});

it('login explains that the server is unreachable', async () => {
  mocked.login.mockRejectedValue(new Error('Network Error'));
  render(<App />);
  await signIn();
  expect(await screen.findByText(/Could not reach the server/)).toBeTruthy();
});

it('a reload while the server restarts keeps the user signed in', async () => {
  startSession('t');
  mocked.getMe.mockRejectedValueOnce(apiError(502, '')).mockResolvedValueOnce(regular);
  render(<App />);
  expect(await screen.findByText(/server is not answering/)).toBeTruthy();
  expect(await screen.findByText('Upload Invoices', {}, { timeout: 5000 })).toBeTruthy();
});

it('a refused session goes to the login screen', async () => {
  startSession('t');
  mocked.getMe.mockImplementationOnce(async () => { endSession(); throw apiError(401, ''); });
  render(<App />);
  expect(await screen.findByText('Sign in to your account')).toBeTruthy();
});

it('returns to the login screen when the session ends', async () => {
  await openAs(regular);
  act(() => endSession());
  expect(await screen.findByText('Sign in to your account')).toBeTruthy();
});

it('regular users do not see the admin pages', async () => {
  await openAs(regular);
  expect(screen.queryByRole('link', { name: 'Users' })).toBeNull();
  expect(screen.queryByRole('link', { name: 'Settings' })).toBeNull();
});

it('admin removes a user after confirming, and never themself', async () => {
  await openAs(admin, 'Users');
  const row = (email: string) => screen.getByText(email, { selector: 'td' }).closest('tr')!;
  await screen.findByText(regular.email, { selector: 'td' });
  expect((within(row(admin.email)).getByRole('button') as HTMLButtonElement).disabled).toBe(true);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  await userEvent.click(within(row(regular.email)).getByRole('button'));
  expect(mocked.deleteUser).not.toHaveBeenCalled();
  await userEvent.click(within(row(regular.email)).getByRole('button'));
  expect(mocked.deleteUser).toHaveBeenCalledWith('2');
  expect(confirm).toHaveBeenCalledTimes(2);
});

it('a duplicate user keeps the form open with the reason', async () => {
  mocked.createUser.mockRejectedValue(apiError(400, 'A user with this email already exists.'));
  await openAs(admin, 'Users');
  await userEvent.click(screen.getByText('Add User'));
  const form = screen.getByText('Add New User').parentElement!.parentElement!;
  await userEvent.type(form.querySelector('input[type=email]')!, 'user@example.test');
  await userEvent.type(form.querySelector('input[type=password]')!, 'long enough');
  await userEvent.click(screen.getByText('Create User'));
  expect(await screen.findByText('A user with this email already exists.')).toBeTruthy();
  expect(screen.getByText('Add New User')).toBeTruthy();
});

it('settings: saving is offered only after a change and sends the new key once', async () => {
  mocked.updateLLMSettings.mockResolvedValue({ settings: { ...settings, effort: 'high' } });
  await openAs(admin, 'Settings');
  const save = () => screen.getByRole('button', { name: 'Save settings' }) as HTMLButtonElement;
  await screen.findByText('AI Model Settings');
  expect(save().disabled).toBe(true);
  await userEvent.selectOptions(screen.getAllByRole('combobox')[0], 'high');
  const key = screen.getByPlaceholderText(/Enter a new key/) as HTMLInputElement;
  await userEvent.type(key, ' sk-new ');
  await userEvent.click(save());
  expect(mocked.updateLLMSettings).toHaveBeenCalledWith({ model: 'claude-opus-5-5', effort: 'high', fallback_model: 'claude-sonnet-5-5', api_key: 'sk-new', clear_api_key: false });
  await waitFor(() => expect(key.value).toBe(''));
  expect(save().disabled).toBe(true);
});

it('settings: the main model cannot stay as its own fallback', async () => {
  mocked.updateLLMSettings.mockResolvedValue({ settings });
  await openAs(admin, 'Settings');
  await screen.findByText('AI Model Settings');
  await userEvent.click(screen.getByRole('radio', { name: /Sonnet/ }));
  await userEvent.click(screen.getByRole('button', { name: 'Save settings' }));
  const sent = mocked.updateLLMSettings.mock.calls[0][0];
  expect(sent.model).toBe('claude-sonnet-5-5');
  expect(sent.fallback_model).not.toBe('claude-sonnet-5-5');
});
