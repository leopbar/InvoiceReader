// The login token. It lives in localStorage, so a reload or a new tab stays signed in.
const TOKEN_KEY = 'invoice-reader-token';

let notifyEnd: () => void = () => {};

export const getToken = () => localStorage.getItem(TOKEN_KEY);

export const startSession = (token: string) => localStorage.setItem(TOKEN_KEY, token);

export const endSession = () => {
  localStorage.removeItem(TOKEN_KEY);
  notifyEnd();
};

/** Runs when the user signs out or the server no longer accepts the token. */
export const onSessionEnd = (callback: () => void) => {
  notifyEnd = callback;
};
