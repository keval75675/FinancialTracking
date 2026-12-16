import { forwardRef, useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { cn } from "../../lib/cn";
import { Input, InputProps } from "./Input";

interface Props extends Omit<InputProps, "value" | "onChange" | "leftIcon" | "rightSlot"> {
	value: string;
	/** called with the text; debounced when `debounceMs` is set */
	onValueChange: (value: string) => void;
	debounceMs?: number;
	/** keyboard hint shown at the right when empty, e.g. "Ctrl K" */
	shortcut?: string;
}

/** Search box with an icon and a clear button. */
export const SearchInput = forwardRef<HTMLInputElement, Props>(function SearchInput(
	{ value, onValueChange, debounceMs = 0, shortcut, placeholder = "Search…", className, "aria-label": ariaLabel, ...rest },
	ref,
) {
	const [text, setText] = useState(value);
	const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

	useEffect(() => setText(value), [value]);
	useEffect(() => () => clearTimeout(timer.current), []);

	const change = (next: string) => {
		setText(next);
		clearTimeout(timer.current);
		if (debounceMs > 0) timer.current = setTimeout(() => onValueChange(next), debounceMs);
		else onValueChange(next);
	};

	return (
		<Input
			ref={ref}
			type='search'
			value={text}
			placeholder={placeholder}
			aria-label={ariaLabel ?? placeholder}
			onChange={(e) => change(e.target.value)}
			onKeyDown={(e) => {
				if (e.key === "Escape" && text) {
					e.stopPropagation();
					change("");
				}
			}}
			leftIcon={
				<Search
					size={16}
					aria-hidden
				/>
			}
			rightSlot={
				text ? (
					<button
						type='button'
						aria-label='Clear search'
						onClick={() => change("")}
						className='grid h-7 w-7 place-items-center rounded-lg text-subtle hover:bg-surface-2 hover:text-fg'
					>
						<X size={15} />
					</button>
				) : shortcut ? (
					<kbd className='mr-1 hidden rounded-md border border-border bg-surface-2 px-1.5 py-0.5 text-[10.5px] font-semibold text-subtle md:inline'>
						{shortcut}
					</kbd>
				) : undefined
			}
			className={cn("min-w-0", className)}
			inputClassName='[&::-webkit-search-cancel-button]:hidden'
			{...rest}
		/>
	);
});

export default SearchInput;
