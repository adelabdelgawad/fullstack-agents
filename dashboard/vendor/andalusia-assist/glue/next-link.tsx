import { forwardRef, type AnchorHTMLAttributes } from "react";
import { useRouter } from "./next-navigation";

const Link = forwardRef<HTMLAnchorElement, AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; prefetch?: boolean }>(function Link({ href, onClick, prefetch: _prefetch, ...props }, ref) {
  const router = useRouter();
  return <a {...props} href={href} ref={ref} onClick={(event) => {
    onClick?.(event);
    if (event.defaultPrevented) return;
    event.preventDefault();
    router.push(href);
  }} />;
});
export default Link;
