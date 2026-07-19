"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { getCurrentUser, registerUser } from "../../lib/auth";

export default function RegisterPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (getCurrentUser()) {
      router.replace("/");
    }
  }, [router]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    if (password !== confirmPassword) {
      setError("As senhas não conferem.");
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      const user = await registerUser({ name, email, password });
      if (!user) {
        setError("Não foi possível criar o usuário. Verifique email, usuário ou senha.");
        return;
      }
      router.replace(`/login?registered=1&email=${encodeURIComponent(email.trim().toLowerCase())}`);
    } catch {
      setError("Não foi possível conectar ao registro Django.");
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
            <h1>Criar usuário</h1>
            <p>Registro Django com JWT</p>
          </div>
        </div>

        <form className="login-form" onSubmit={handleSubmit}>
          <label>
            <span>Nome</span>
            <input
              autoComplete="name"
              onChange={(event) => setName(event.target.value)}
              placeholder="Seu nome"
              type="text"
              value={name}
            />
          </label>

          <label>
            <span>Email</span>
            <input
              autoComplete="email"
              onChange={(event) => setEmail(event.target.value)}
              placeholder="seu.email@dominio.com"
              type="email"
              value={email}
            />
          </label>

          <label>
            <span>Senha</span>
            <input
              autoComplete="new-password"
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Crie uma senha"
              type="password"
              value={password}
            />
          </label>

          <label>
            <span>Confirmar senha</span>
            <input
              autoComplete="new-password"
              onChange={(event) => setConfirmPassword(event.target.value)}
              placeholder="Repita a senha"
              type="password"
              value={confirmPassword}
            />
          </label>

          {error ? <p className="login-error">{error}</p> : null}

          <button
            className="button primary login-submit"
            disabled={isSubmitting || !email.trim() || !password || !confirmPassword}
            type="submit"
          >
            {isSubmitting ? "Criando..." : "Criar conta"}
          </button>
        </form>

        <p className="login-switch">
          Já tem usuário? <Link href="/login">Entrar</Link>
        </p>
      </section>
    </main>
  );
}
