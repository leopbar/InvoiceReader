import React, { createContext, useContext, useEffect, useState } from 'react';
import { getMe, login, logout, type User } from '../services/api';
import { getToken, onSessionEnd } from '../services/session';

type AuthContextType = {
  user: User | null;
  isAdmin: boolean;
  loading: boolean;
  serverDown: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [serverDown, setServerDown] = useState(false);

  useEffect(() => {
    onSessionEnd(() => setUser(null));
    if (!getToken()) {
      setLoading(false);
      return;
    }
    let retry: number | undefined;
    const restore = async () => {
      try {
        setUser(await getMe());
      } catch {
        // A refused token is already gone from the session. Otherwise the server is
        // restarting (a deploy): the user is still signed in, so wait for it.
        if (getToken()) {
          setServerDown(true);
          retry = window.setTimeout(restore, 3000);
          return;
        }
      }
      setServerDown(false);
      setLoading(false);
    };
    restore();
    return () => window.clearTimeout(retry);
  }, []);

  const signIn = async (email: string, password: string) => {
    setUser(await login(email, password));
  };

  return (
    <AuthContext.Provider value={{ user, isAdmin: user?.role === 'admin', loading, serverDown, signIn, signOut: logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
