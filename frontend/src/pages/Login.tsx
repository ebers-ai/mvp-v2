import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { authenticate, getAllUsers, getCurrentUser } from "@/lib/auth";

const Login = () => {
  const users = getAllUsers();
  const navigate = useNavigate();
  const [email, setEmail] = useState(users[0]?.email || "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (getCurrentUser()) {
      navigate("/", { replace: true });
    }
  }, [navigate]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const user = authenticate(email, password);

    if (!user) {
      setError("Credenciais inválidas.");
      return;
    }

    setError(null);
    navigate("/");
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6">
        <div className="mb-5 text-center">
          <h1 className="text-lg font-semibold">Login Ebers</h1>
          <p className="mt-1 text-xs font-mono text-muted-foreground">Entre com um dos 3 usuários iniciais</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label className="text-xs font-mono text-muted-foreground">Usuário</label>
            <select
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm"
            >
              {users.map((user) => (
                <option key={user.id} value={user.email}>
                  {user.name} ({user.crm})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-xs font-mono text-muted-foreground">Senha</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Digite a senha"
              className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm"
            />
          </div>

          {error ? (
            <p className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-xs font-mono text-status-error">
              {error}
            </p>
          ) : null}

          <button
            type="submit"
            className="h-10 w-full rounded-md bg-foreground text-sm font-medium text-background transition-colors hover:bg-foreground/90"
          >
            Entrar
          </button>
        </form>

        <div className="mt-4 rounded-md border border-border bg-background p-3">
          <p className="text-[11px] font-mono text-muted-foreground">Senhas iniciais:</p>
          <p className="mt-1 text-xs text-muted-foreground">ana.silva@hospital.com: ana123</p>
          <p className="text-xs text-muted-foreground">bruno.carvalho@hospital.com: bruno123</p>
          <p className="text-xs text-muted-foreground">luiza.prado@hospital.com: luiza123</p>
        </div>
      </div>
    </div>
  );
};

export default Login;
