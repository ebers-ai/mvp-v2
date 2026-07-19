"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { authenticate, getCurrentUser } from "../../lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [notice, setNotice] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (getCurrentUser()) {
      router.replace("/");
      return;
    }
    const params = new URLSearchParams(window.location.search);
    if (params.get("registered") === "1") {
      setNotice("Usuário criado. Agora faça login para entrar no painel.");
      const registeredEmail = params.get("email");
      if (registeredEmail) {
        setEmail(registeredEmail);
      }
    }
  }, [router]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    setIsSubmitting(true);
    setError(null);
    try {
      const user = await authenticate(email, password);
      if (!user) {
        setError("Credenciais inválidas.");
        return;
      }
      router.replace("/");
    } catch {
      setError("Não foi possível conectar ao login Django JWT.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="login-brand">
          <img src="/img/icon.png" alt="Ebers" />
          <div>
            <h1>Ebers Login</h1>
            <p>Acesse com seu usuário Django</p>
          </div>
        </div>

        <form className="login-form" onSubmit={handleSubmit}>
          {notice ? <p className="login-notice">{notice}</p> : null}

          <label>
            <span>Email ou usuário</span>
            <input
              autoComplete="username"
              onChange={(event) => setEmail(event.target.value)}
              placeholder="seu.email@dominio.com"
              type="text"
              value={email}
            />
          </label>

          <label>
            <span>Senha</span>
            <input
              autoComplete="current-password"
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Digite a senha"
              type="password"
              value={password}
            />
          </label>

          {error ? <p className="login-error">{error}</p> : null}

          <button className="button primary login-submit" disabled={isSubmitting || !email.trim() || !password} type="submit">
            {isSubmitting ? "Entrando..." : "Entrar"}
          </button>
        </form>

        <p className="login-switch">
          Ainda não tem usuário? <Link href="/register">Criar conta</Link>
        </p>
      </section>
    </main>
  );
}
