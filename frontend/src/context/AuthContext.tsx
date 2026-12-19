import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { auth, type Me } from "../api/endpoints";

interface AuthValue {
  me: Me | null;
  loading: boolean;
}

const AuthContext = createContext<AuthValue | null>(null);

// Loads who the app is acting as. In open mode that is the local administrator, so there is nothing to sign in to.
export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    auth
      .me()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setLoading(false));
  }, []);

  const value = useMemo(() => ({ me, loading }), [me, loading]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
