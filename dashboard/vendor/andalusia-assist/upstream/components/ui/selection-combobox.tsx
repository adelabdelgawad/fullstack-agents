"use client";

import * as React from "react";
import { Combobox } from "@base-ui/react/combobox";
import { SearchIcon } from "lucide-react";

import { InputGroup, InputGroupAddon } from "@/components/ui/input-group";
import {
  SELECTION_MAX_VISIBLE_OPTIONS,
  SELECTION_OPTIONS_VIEWPORT_CLASSNAME,
} from "@/components/ui/selection-control-contract";
import { cn } from "@/lib/utils";

function SelectionComboboxPopup({
  className,
  positionerClassName,
  align = "start",
  side = "bottom",
  sideOffset = 4,
  ...props
}: Combobox.Popup.Props &
  Pick<Combobox.Positioner.Props, "align" | "side" | "sideOffset"> & {
    positionerClassName?: string;
  }) {
  return (
    <Combobox.Portal>
      <Combobox.Positioner
        align={align}
        side={side}
        sideOffset={sideOffset}
        className={cn("isolate z-50", positionerClassName)}
      >
        <Combobox.Popup
          data-slot="selection-combobox-popup"
          className={cn(
            "flex max-h-(--available-height) w-(--anchor-width) min-w-56 max-w-[calc(100vw-1rem)] origin-(--transform-origin) flex-col overflow-hidden rounded-md border border-border bg-popover p-1 text-sm text-popover-foreground shadow-[var(--elevation-3)] outline-none duration-150 data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0 data-closed:zoom-out-95",
            className,
          )}
          {...props}
        />
      </Combobox.Positioner>
    </Combobox.Portal>
  );
}

function SelectionComboboxInput({
  className,
  wrapperClassName,
  ...props
}: Combobox.Input.Props & { wrapperClassName?: string }) {
  return (
    <div
      data-slot="selection-combobox-input-wrapper"
      className={cn("p-1 pb-0", wrapperClassName)}
    >
      <InputGroup className="h-8! bg-input/50">
        <Combobox.Input
          data-slot="selection-combobox-input"
          className={cn(
            "w-full text-sm outline-hidden disabled:cursor-not-allowed disabled:opacity-50",
            className,
          )}
          {...props}
        />
        <InputGroupAddon>
          <SearchIcon className="size-4 shrink-0 opacity-50" />
        </InputGroupAddon>
      </InputGroup>
    </div>
  );
}

function SelectionComboboxList({ className, ...props }: Combobox.List.Props) {
  return (
    <Combobox.List
      data-slot="selection-combobox-list"
      data-max-visible-options={SELECTION_MAX_VISIBLE_OPTIONS}
      className={cn(
        SELECTION_OPTIONS_VIEWPORT_CLASSNAME,
        "min-h-0 scroll-py-1 overflow-x-hidden p-1 outline-none",
        className,
      )}
      {...props}
    />
  );
}

function SelectionComboboxItem({ className, ...props }: Combobox.Item.Props) {
  return (
    <Combobox.Item
      data-slot="selection-combobox-item"
      className={cn(
        "relative my-px flex min-h-8 cursor-default items-center gap-2 rounded-md px-2 py-1 text-sm outline-hidden select-none hover:bg-hover hover:text-fg data-disabled:pointer-events-none data-disabled:opacity-50 data-highlighted:bg-hover data-highlighted:text-fg [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
        className,
      )}
      {...props}
    />
  );
}

function SelectionComboboxGroup({ className, ...props }: Combobox.Group.Props) {
  return (
    <Combobox.Group
      data-slot="selection-combobox-group"
      className={cn("overflow-hidden text-foreground", className)}
      {...props}
    />
  );
}

function SelectionComboboxGroupLabel({
  className,
  ...props
}: Combobox.GroupLabel.Props) {
  return (
    <Combobox.GroupLabel
      data-slot="selection-combobox-group-label"
      className={cn("px-2 py-1.5 text-xs font-medium text-muted-foreground", className)}
      {...props}
    />
  );
}

function SelectionComboboxEmpty({ className, ...props }: Combobox.Empty.Props) {
  return (
    <Combobox.Empty
      data-slot="selection-combobox-empty"
      className={cn("py-6 text-center text-sm empty:p-0", className)}
      {...props}
    />
  );
}

export {
  Combobox as SelectionCombobox,
  SelectionComboboxEmpty,
  SelectionComboboxGroup,
  SelectionComboboxGroupLabel,
  SelectionComboboxInput,
  SelectionComboboxItem,
  SelectionComboboxList,
  SelectionComboboxPopup,
};
