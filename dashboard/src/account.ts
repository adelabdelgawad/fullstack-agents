/// <reference types="vite/client" />
export function isAdmin(): boolean {
  const role = typeof document === "undefined" ? undefined : document.documentElement.dataset.role;
  return role === "admin" || (!role && import.meta.env.DEV);
}
