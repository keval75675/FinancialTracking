import { KeyboardEvent, ReactNode, useId, useMemo, useState } from "react";
import { Check, ChevronsUpDown, Search, X } from "lucide-react";
import { cn } from "../../lib/cn";
import { fieldClass } from "./Input";
import { Popover, PopoverContent, PopoverTrigger } from "./Popover";

export interface ComboboxOption {
	value: string;
	label: string;
	/** second line (e.g. scheme code, account number) */
	description?: string;
	/** optional leading element (icon / dot) */
	prefix?: ReactNode;
}

interface Props {
	options: ComboboxOption[];
	value: string | null | undefined;
	onChange: (value: string) => void;
	placeholder?: string;
	searchPlaceholder?: string;
	emptyText?: string;
	/** show a clear (x) button when a value is selected */
	clearable?: boolean;
	disabled?: boolean;
	invalid?: boolean;
	id?: string;
	"aria-label"?: string;
	"aria-describedby"?: string;
	className?: string;
}

/** Searchable single select for long lists (categories, funds, accounts). Keyboard: ↑ ↓ Enter Esc. */
export function Combobox({
	options,
	value,
	onChange,
	placeholder = "Select…",
	searchPlaceholder = "Search…",
	emptyText = "No matches",
	clearable,
	disabled,
	invalid,
	id,
	className,
	...aria
}: Props) {
	const [open, setOpen] = useState(false);
	const [query, setQuery] = useState("");
	const [active, setActive] = useState(0);
	const listId = `cb-list-${useId()}`;
	const selected = options.find((o) => o.value === value);

	const filtered = useMemo(() => {
		const q = query.trim().toLowerCase();
		return q ? options.filter((o) => `${o.label} ${o.description ?? ""}`.toLowerCase().includes(q)) : options;
	}, [options, query]);

	const choose = (option: ComboboxOption) => {
		onChange(option.value);
		setOpen(false);
		setQuery("");
	};

	const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
		if (event.key === "ArrowDown") {
			event.preventDefault();
			setActive((i) => Math.min(i + 1, filtered.length - 1));
		} else if (event.key === "ArrowUp") {
			event.preventDefault();
			setActive((i) => Math.max(i - 1, 0));
		} else if (event.key === "Enter") {
			event.preventDefault();
			if (filtered[active]) choose(filtered[active]);
		}
	};

	return (
		<Popover
			open={open}
			onOpenChange={(o) => {
				setOpen(o);
				if (o)
					setActive(
						Math.max(
							0,
							filtered.findIndex((f) => f.value === value),
						),
					);
				else setQuery("");
			}}
		>
			<div className={cn("relative", className)}>
				<PopoverTrigger asChild>
					<button
						id={id}
						type='button'
						role='combobox'
						aria-expanded={open}
						aria-haspopup='listbox'
						aria-controls={open ? listId : undefined}
						aria-invalid={invalid || undefined}
						disabled={disabled}
						className={cn(fieldClass(invalid), "flex h-11 items-center gap-2 pl-3.5 pr-10 text-left md:h-10")}
						{...aria}
					>
						{selected?.prefix}
						<span className={cn("flex-1 truncate", !selected && "text-subtle")}>{selected ? selected.label : placeholder}</span>
					</button>
				</PopoverTrigger>
				{clearable && selected && !disabled ? (
					<button
						type='button'
						aria-label='Clear selection'
						onClick={() => onChange("")}
						className='absolute right-2 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-lg text-subtle hover:bg-surface-2 hover:text-fg'
					>
						<X size={15} />
					</button>
				) : (
					<ChevronsUpDown
						size={16}
						aria-hidden
						className='pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-subtle'
					/>
				)}
			</div>
			<PopoverContent
				className='w-[var(--radix-popover-trigger-width)] min-w-[240px] p-2'
				onOpenAutoFocus={(e) => e.preventDefault()}
			>
				<div className='relative mb-2'>
					<Search
						size={15}
						aria-hidden
						className='pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle'
					/>
					<input
						autoFocus
						value={query}
						onChange={(e) => {
							setQuery(e.target.value);
							setActive(0);
						}}
						onKeyDown={onKeyDown}
						placeholder={searchPlaceholder}
						aria-label={searchPlaceholder}
						aria-controls={listId}
						aria-activedescendant={filtered[active] ? `${listId}-${active}` : undefined}
						className='h-10 w-full rounded-lg border border-border bg-surface-2 pl-9 pr-3 text-sm text-fg placeholder:text-subtle focus:border-primary focus:outline-none'
					/>
				</div>
				<ul
					id={listId}
					role='listbox'
					className='max-h-64 overflow-y-auto'
				>
					{filtered.length === 0 && <li className='px-3 py-6 text-center text-sm text-muted'>{emptyText}</li>}
					{filtered.map((option, index) => {
						const isSelected = option.value === value;
						return (
							<li
								key={option.value}
								id={`${listId}-${index}`}
								role='option'
								aria-selected={isSelected}
								onMouseEnter={() => setActive(index)}
								onClick={() => choose(option)}
								className={cn(
									"flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-sm",
									index === active ? "bg-surface-2" : "",
									isSelected && "font-semibold text-primary",
								)}
							>
								{option.prefix}
								<span className='min-w-0 flex-1'>
									<span className='block truncate'>{option.label}</span>
									{option.description && (
										<span className='block truncate text-xs font-normal text-muted'>{option.description}</span>
									)}
								</span>
								{isSelected && (
									<Check
										size={15}
										aria-hidden
									/>
								)}
							</li>
						);
					})}
				</ul>
			</PopoverContent>
		</Popover>
	);
}

export default Combobox;
