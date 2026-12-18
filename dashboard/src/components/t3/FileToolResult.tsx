/*
MIT License

Copyright (c) 2026 T3 Tools Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/

import { cn } from "./utils";

export const fileToolResultFrameClassName = "rounded-md border border-border/70 bg-muted/45";

export const fileToolResultTextClassName =
  "font-mono text-(length:--font-size-code,var(--text-2xs)) leading-relaxed select-text";

export const fileToolResultGridClassName = "grid grid-cols-[auto_minmax(0,1fr)] gap-x-3";

export const fileToolResultLineNumberClassName = "text-right tabular-nums select-none";

export function FileToolResultPath(props: {
  readonly path: string;
  readonly className?: string;
  readonly keepFileName?: boolean;
}) {
  const slash = props.path.lastIndexOf("/");
  return (
    <span
      className={cn(
        props.keepFileName && "flex min-w-0 items-baseline overflow-hidden",
        props.className,
      )}
    >
      {slash >= 0 ? (
        <span
          className={cn(
            "text-muted-foreground/70",
            props.keepFileName && "min-w-0 truncate [direction:rtl]",
          )}
        >
          <bdi dir="ltr">{props.path.slice(0, slash + 1)}</bdi>
        </span>
      ) : null}
      <span
        className={cn("text-foreground/90", props.keepFileName && "max-w-full shrink-0 truncate")}
      >
        {props.path.slice(slash + 1)}
      </span>
    </span>
  );
}
