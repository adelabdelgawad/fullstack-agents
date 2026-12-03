"use client";

import * as React from "react";
import { CheckIcon, ChevronDownIcon, XIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  SelectionCombobox,
  SelectionComboboxEmpty,
  SelectionComboboxGroup,
  SelectionComboboxInput,
  SelectionComboboxItem,
  SelectionComboboxList,
  SelectionComboboxPopup,
} from "@/components/ui/selection-combobox";
import { orderSelectedFirst, stableCommandFilter } from "@/components/ui/selection-control-contract";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { useLanguage } from "@/hooks/use-language";
import { cn } from "@/lib/utils";

export interface SingleSelectOption {
  value: string;
  label: string;
  hint?: string;
  icon?: React.ComponentType<{ className?: string }>;
  iconClassName?: string;
  disabled?: boolean;
}

export interface SingleSelectProps {
  options: SingleSelectOption[] | undefined;
  value: string | null;
  onValueChange: (value: string | null) => void;
  placeholder?: string;
  searchPlaceholder?: string;
  emptyMessage?: React.ReactNode;
  isLoading?: boolean;
  disabled?: boolean;
  clearable?: boolean;
  searchable?: boolean;
  readOnly?: boolean;
  toggleSelected?: boolean;
  // Lists the value selected when the popover opened above the rest.
  selectedFirst?: boolean;
  startAdornment?: React.ReactNode;
  renderValue?: (option: SingleSelectOption | undefined) => React.ReactNode;
  renderOption?: (option: SingleSelectOption, selected: boolean) => React.ReactNode;
  /** Rendered in the popup footer below Clear; receives a callback that closes the popup. */
  footerAction?: (close: () => void) => React.ReactNode;
  id?: string;
  className?: string;
  popoverClassName?: string;
  name?: string;
  onBlur?: React.FocusEventHandler<HTMLButtonElement>;
  "aria-invalid"?: React.AriaAttributes["aria-invalid"];
  "aria-describedby"?: string;
  "aria-errormessage"?: string;
  "aria-label"?: string;
  "aria-labelledby"?: string;
}

export function getNextSingleSelectValue(
  currentValue: string | null,
  nextValue: string | null,
  toggleSelected: boolean,
): string | null {
  return toggleSelected && nextValue === currentValue ? null : nextValue;
}

interface SingleSelectMenuProps {
  options: SingleSelectOption[];
  value: string | null;
  searchable: boolean;
  searchPlaceholder: string;
  emptyMessage: React.ReactNode;
  placeholder: string;
  isLoading: boolean;
  readOnly: boolean;
  clearable: boolean;
  renderOption?: SingleSelectProps["renderOption"];
  footerAction?: SingleSelectProps["footerAction"];
  closePopup: () => void;
}

function SingleSelectMenu({
  options,
  value,
  searchable,
  searchPlaceholder,
  emptyMessage,
  placeholder,
  isLoading,
  readOnly,
  clearable,
  renderOption,
  footerAction,
  closePopup,
}: SingleSelectMenuProps) {
  const { t } = useLanguage();
  const filteredValues = SelectionCombobox.useFilteredItems() as string[];
  const optionByValue = React.useMemo(
    () => new Map(options.map((option) => [option.value, option])),
    [options],
  );

  return (
    <>
      <SelectionComboboxInput
        wrapperClassName={searchable ? undefined : "sr-only"}
        placeholder={searchPlaceholder}
        aria-label={searchable ? searchPlaceholder : placeholder}
        readOnly={!searchable}
      />
      <SelectionComboboxList aria-label={placeholder}>
        {isLoading ? (
          <div className="flex h-8 items-center justify-center"><Spinner /></div>
        ) : (
          <>
            <SelectionComboboxEmpty>{emptyMessage}</SelectionComboboxEmpty>
            <SelectionComboboxGroup>
              {filteredValues.map((entry) => {
                const option = optionByValue.get(entry);
                if (!option) return null;
                const selected = value === option.value;
                const Icon = option.icon;
                return (
                  <SelectionComboboxItem
                    key={option.value}
                    value={option.value}
                    disabled={option.disabled || readOnly}
                  >
                    {renderOption ? renderOption(option, selected) : (
                      <>
                        {Icon && <Icon className={cn("size-4 shrink-0 text-muted-foreground", option.iconClassName)} />}
                        <span className="min-w-0 flex-1 truncate">{option.label}</span>
                        {option.hint && (
                          <span className="shrink-0 text-xs text-muted-foreground">{option.hint}</span>
                        )}
                      </>
                    )}
                    <CheckIcon aria-hidden="true" className={cn("ms-auto size-4", selected ? "opacity-100" : "opacity-0")} />
                  </SelectionComboboxItem>
                );
              })}
            </SelectionComboboxGroup>
          </>
        )}
      </SelectionComboboxList>
      {(footerAction || (clearable && value !== null && !readOnly && !isLoading)) && (
        <div className="border-t border-border p-1">
          {clearable && value !== null && !readOnly && !isLoading && (
            <SelectionCombobox.Clear
              render={
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="w-full justify-start text-muted-foreground"
                >
                  <XIcon className="shrink-0" />
                  {t.common.select.clearSelection}
                </Button>
              }
            />
          )}
          {footerAction?.(closePopup)}
        </div>
      )}
    </>
  );
}

function DefaultSingleSelectValue({
  option,
  placeholder,
  pending,
}: {
  option: SingleSelectOption | undefined;
  placeholder: string;
  pending: boolean;
}) {
  if (pending) {
    return <Skeleton aria-hidden data-slot="single-select-value-pending" className="h-4 w-24" />;
  }
  if (!option) return <span data-slot="single-select-value" className="truncate text-muted-foreground">{placeholder}</span>;
  const Icon = option.icon;
  return (
    <span className="flex min-w-0 items-center gap-2">
      {Icon && <Icon className={cn("size-4 shrink-0 text-muted-foreground", option.iconClassName)} />}
      <span data-slot="single-select-value" className="min-w-0 flex-1 truncate">{option.label}</span>
      {option.hint && <span className="shrink-0 text-xs text-muted-foreground">{option.hint}</span>}
    </span>
  );
}

export function getSingleSelectOptionList(
  options: SingleSelectOption[] | undefined,
  pinnedValue: string | null,
  selectedFirst: boolean,
): SingleSelectOption[] {
  const list = options ?? [];
  return selectedFirst ? orderSelectedFirst(list, new Set(pinnedValue ? [pinnedValue] : [])) : list;
}

export const SingleSelect = React.forwardRef<HTMLButtonElement, SingleSelectProps>(function SingleSelect({
  options,
  value,
  onValueChange,
  placeholder,
  searchPlaceholder,
  emptyMessage,
  isLoading = false,
  disabled = false,
  clearable = false,
  searchable = true,
  readOnly = false,
  toggleSelected = false,
  selectedFirst = false,
  startAdornment,
  renderValue,
  renderOption,
  footerAction,
  id,
  className,
  popoverClassName,
  name,
  onBlur,
  "aria-invalid": ariaInvalid,
  "aria-describedby": ariaDescribedBy,
  "aria-errormessage": ariaErrorMessage,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
}, ref) {
  const { t } = useLanguage();
  const resolvedPlaceholder = placeholder ?? t.forms.selectPlaceholder;
  const resolvedSearchPlaceholder = searchPlaceholder ?? t.forms.search;
  const resolvedEmptyMessage = emptyMessage ?? t.forms.noResults;
  const [open, setOpen] = React.useState(false);
  const [search, setSearch] = React.useState("");
  const [pinnedValue, setPinnedValue] = React.useState(value);
  const optionList = React.useMemo(
    () => getSingleSelectOptionList(options, pinnedValue, selectedFirst),
    [options, pinnedValue, selectedFirst],
  );
  const optionByValue = React.useMemo(
    () => new Map(optionList.map((option) => [option.value, option])),
    [optionList],
  );
  const selectedOption = value === null ? undefined : optionByValue.get(value);
  // An unresolved value stays out of the DOM.
  const selectionPending = isLoading && value !== null && selectedOption === undefined;
  const comboboxValue = selectedOption ? value : null;

  const handleValueChange = (nextValue: string | null) => {
    onValueChange(getNextSingleSelectValue(value, nextValue, toggleSelected));
    setOpen(false);
  };
  const handleOpenChange = (nextOpen: boolean) => {
    if (disabled && nextOpen) return;
    setOpen(nextOpen);
    if (nextOpen) setPinnedValue(value);
    if (!nextOpen) setSearch("");
  };
  const filterOption = React.useCallback((entry: string, query: string) => {
    const option = optionByValue.get(entry);
    const searchableValue = option
      ? [option.label, option.value, option.hint].filter(Boolean).join(" ")
      : entry;
    return stableCommandFilter(searchableValue, query) > 0;
  }, [optionByValue]);

  return (
    <SelectionCombobox.Root<string>
      id={id}
      name={name}
      items={isLoading ? [] : optionList.map((option) => option.value)}
      value={comboboxValue}
      onValueChange={handleValueChange}
      inputValue={searchable ? search : ""}
      onInputValueChange={(nextSearch) => {
        if (searchable) setSearch(nextSearch);
      }}
      filter={searchable ? filterOption : null}
      itemToStringLabel={(entry) => optionByValue.get(entry)?.label ?? (selectionPending ? "" : entry)}
      open={open}
      onOpenChange={handleOpenChange}
      disabled={disabled}
      readOnly={readOnly}
      autoHighlight
    >
      <SelectionCombobox.Trigger
        id={id}
        ref={ref}
        onBlur={onBlur}
        aria-busy={isLoading || undefined}
        aria-invalid={ariaInvalid}
        aria-describedby={ariaDescribedBy}
        aria-errormessage={ariaErrorMessage}
        aria-readonly={readOnly || undefined}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        render={
          <Button
            type="button"
            variant="outline"
            data-selection-control="single"
            className={cn(
              "w-full min-w-0 justify-between font-normal aria-expanded:border-primary aria-expanded:bg-hover",
              readOnly && "cursor-default",
              className,
            )}
          >
            <span className="flex min-w-0 flex-1 items-center gap-2">
              {startAdornment}
              {renderValue
                ? renderValue(selectedOption)
                : <DefaultSingleSelectValue option={selectedOption} placeholder={resolvedPlaceholder} pending={selectionPending} />}
            </span>
            <span className="ms-2 flex shrink-0 items-center gap-1">
              {isLoading && <Spinner className="size-3.5" />}
              <ChevronDownIcon className="shrink-0 opacity-50" />
            </span>
          </Button>
        }
      />
      <SelectionComboboxPopup className={popoverClassName}>
        <SingleSelectMenu
          options={optionList}
          value={value}
          searchable={searchable}
          searchPlaceholder={resolvedSearchPlaceholder}
          emptyMessage={resolvedEmptyMessage}
          placeholder={resolvedPlaceholder}
          isLoading={isLoading}
          readOnly={readOnly}
          clearable={clearable}
          renderOption={renderOption}
          footerAction={footerAction}
          closePopup={() => setOpen(false)}
        />
      </SelectionComboboxPopup>
    </SelectionCombobox.Root>
  );
});

SingleSelect.displayName = "SingleSelect";
