// Who is signed in, and the sign-out button.

import { useAuth } from "../../lib/AuthContext";
import { Button } from "../atoms/Button";

export function UserMenu() {
  const { me, signOut } = useAuth();
  if (!me) return null;
  return (
    <div className="user-menu" data-testid="user-menu">
      <span data-testid="user-name">{me.name}</span>
      <Button type="button" data-testid="logout" onClick={() => void signOut()}>
        Cerrar sesión
      </Button>
    </div>
  );
}
