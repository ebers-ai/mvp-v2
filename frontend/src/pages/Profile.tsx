import { ChangeEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getCurrentUser, logout, setUserPhoto, subscribeAuth } from "@/lib/auth";

const Profile = () => {
  const navigate = useNavigate();
  const [user, setUser] = useState(getCurrentUser());

  useEffect(() => {
    const sync = () => setUser(getCurrentUser());
    sync();
    return subscribeAuth(sync);
  }, []);

  const handlePhotoChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file || !user) return;

    const reader = new FileReader();
    reader.onload = () => {
      const value = typeof reader.result === "string" ? reader.result : null;
      setUserPhoto(user.id, value);
      setUser(getCurrentUser());
    };
    reader.readAsDataURL(file);
  };

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  if (!user) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <p className="text-sm text-muted-foreground">Usuário não autenticado.</p>
      </div>
    );
  }

  return (
    <div className="mx-auto h-full w-full max-w-3xl overflow-y-auto p-4 sm:p-6">
      <div className="rounded-lg border border-border bg-card p-5 sm:p-6">
        <h1 className="text-lg font-semibold text-foreground">Perfil do médico</h1>
        <p className="mt-1 text-xs font-mono text-muted-foreground">Dados da conta e preferências</p>

        <div className="mt-5 space-y-4 text-sm">
          <div className="rounded-md border border-border bg-background p-3">
            <p className="text-xs font-mono text-muted-foreground">Foto</p>
            <div className="mt-2 flex items-center gap-3">
              <div className="h-12 w-12 overflow-hidden rounded-full border border-border bg-accent">
                {user.photoDataUrl ? (
                  <img src={user.photoDataUrl} alt="Foto do médico" className="h-full w-full object-cover" />
                ) : null}
              </div>
              <label className="inline-flex cursor-pointer items-center rounded-md border border-border bg-card px-3 py-2 text-xs font-mono text-muted-foreground hover:text-foreground">
                Enviar fotinha
                <input type="file" accept="image/*" className="hidden" onChange={handlePhotoChange} />
              </label>
            </div>
          </div>

          <div className="rounded-md border border-border bg-background p-3">
            <p className="text-xs font-mono text-muted-foreground">Nome</p>
            <p className="mt-1 font-medium">{user.name}</p>
          </div>

          <div className="rounded-md border border-border bg-background p-3">
            <p className="text-xs font-mono text-muted-foreground">CRM</p>
            <p className="mt-1 font-medium">{user.crm}</p>
          </div>

          <div className="rounded-md border border-border bg-background p-3">
            <p className="text-xs font-mono text-muted-foreground">Email</p>
            <p className="mt-1 font-medium">{user.email}</p>
          </div>

          <div className="rounded-md border border-border bg-background p-3">
            <p className="text-xs font-mono text-muted-foreground">Preferências</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Notificações clínicas em tempo real e resumo automático ao concluir pipeline.
            </p>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="w-full rounded-md border border-status-error/40 bg-status-error/15 px-3 py-2 text-sm font-medium text-status-error transition-colors hover:bg-status-error/20"
          >
            Sair
          </button>
        </div>
      </div>
    </div>
  );
};

export default Profile;
