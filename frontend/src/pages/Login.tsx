import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { authenticate, getCurrentUser } from "@/lib/auth";

const Login = () => {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (getCurrentUser()) {
      navigate("/", { replace: true });
    }
  }, [navigate]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    setIsSubmitting(true);
    try {
      const user = await authenticate(email, password);
      if (!user) {
        setError("Credenciais inválidas.");
        return;
      }
      setError(null);
      navigate("/");
    } catch {
      setError("Não foi possível conectar ao serviço de login.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6">
        <div className="mb-5 text-center">
          <div className="mx-auto mb-2 inline-flex items-center gap-2">
            <img src="/img/icon.png" alt="Ebers" className="h-8 w-8 rounded-md object-cover" />
            <h1 className="text-lg font-semibold">Ebers Login</h1>
          </div>
          <p className="mt-1 text-xs font-mono text-muted-foreground">Acesse com seu email e senha</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label className="text-xs font-mono text-muted-foreground">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="seu.email@dominio.com"
              className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm"
            />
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
            disabled={isSubmitting}
            className="h-10 w-full rounded-md bg-foreground text-sm font-medium text-background transition-colors hover:bg-foreground/90"
          >
            {isSubmitting ? "Entrando..." : "Entrar"}
          </button>
        </form>
      </div>
    </div>
  );
};

export default Login;
