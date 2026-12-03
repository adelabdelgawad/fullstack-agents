"use client"

import { cn } from "@/lib/utils"
import { Loader2Icon } from "lucide-react"
import { useLanguage } from "@/hooks/use-language"

function Spinner({ className, "aria-label": ariaLabel, ...props }: React.ComponentProps<"svg">) {
  const { t } = useLanguage()
  return (
    <Loader2Icon role="status" aria-label={ariaLabel ?? t.common.status.loading} className={cn("size-4 animate-spin", className)} {...props} />
  )
}

export { Spinner }
