import { KeyboardEvent, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight, CornerDownLeft, LucideIcon, Moon, Palette, Search } from "lucide-react";
import { cn } from "../../lib/cn";
import { NAV_SECTIONS } from "../../app/navigation";
import { useTheme } from "../../theme";
import { ResponsiveDialog } from "../ui/ResponsiveDialog";
import { useQuickAdd } from "./QuickAddProvider";

interface Command {
	id: string;
	label: string;
	group: string;
	icon: LucideIcon;
	hint?: string;
	keywords?: string;
	run: () => void;
}

interface Props {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	onAppearance: () => void;
}

/** Ctrl / ⌘ K: jump to any page or run an action (add a transaction, switch theme). */
export function CommandMenu({ open, onOpenChange, onAppearance }: Props) {
	const navigate = useNavigate();
	const { openQuickAdd } = useQuickAdd();
	const { toggleMode } = useTheme();
	const [query, setQuery] = useState("");
	const [active, setActive] = useState(0);

	const commands = useMemo<Command[]>(() => {
		const close = (fn: () => void) => () => {
			onOpenChange(false);
			fn();
		};
		const actions: Command[] = [
			{
				id: "add-expense",
				label: "Add expense",
				group: "Actions",
				icon: ArrowUpRight,
				keywords: "new transaction spend",
				run: close(() => openQuickAdd("expense")),
			},
			{
				id: "add-income",
				label: "Add income",
				group: "Actions",
				icon: ArrowDownLeft,
				keywords: "new transaction salary",
				run: close(() => openQuickAdd("income")),
			},
			{
				id: "add-transfer",
				label: "Add transfer",
				group: "Actions",
				icon: ArrowLeftRight,
				keywords: "new transaction",
				run: close(() => openQuickAdd("transfer")),
			},
			{ id: "theme", label: "Toggle dark mode", group: "Actions", icon: Moon, keywords: "theme light dark", run: close(toggleMode) },
			{
				id: "appearance",
				label: "Appearance…",
				group: "Actions",
				icon: Palette,
				keywords: "theme palette colour density",
				run: close(onAppearance),
			},
		];
		const pages: Command[] = NAV_SECTIONS.flatMap((section) =>
			section.items.map((item) => ({
				id: `page-${item.key}`,
				label: item.label,
				group: section.label,
				icon: item.icon,
				hint: item.description,
				keywords: item.keywords,
				run: close(() => navigate(item.to)),
			})),
		);
		return [...pages, ...actions];
	}, [navigate, onOpenChange, openQuickAdd, toggleMode, onAppearance]);

	const results = useMemo(() => {
		const q = query.trim().toLowerCase();
		if (!q) return commands;
		return commands.filter((c) => `${c.label} ${c.group} ${c.hint ?? ""} ${c.keywords ?? ""}`.toLowerCase().includes(q));
	}, [commands, query]);

	useEffect(() => {
		if (open) {
			setQuery("");
			setActive(0);
		}
	}, [open]);

	const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
		if (event.key === "ArrowDown") {
			event.preventDefault();
			setActive((i) => Math.min(i + 1, results.length - 1));
		} else if (event.key === "ArrowUp") {
			event.preventDefault();
			setActive((i) => Math.max(i - 1, 0));
		} else if (event.key === "Enter") {
			event.preventDefault();
			results[active]?.run();
		}
	};

	let lastGroup = "";
	return (
		<ResponsiveDialog
			open={open}
			onOpenChange={onOpenChange}
			title='Search'
			hideHeader
			size='xl'
			mobile='dialog'
			bodyClassName='p-0'
			className='md:mt-[-12vh]'
		>
			<div className='flex items-center gap-3 border-b border-border px-4'>
				<Search
					size={18}
					aria-hidden
					className='text-subtle'
				/>
				<input
					autoFocus
					value={query}
					onChange={(e) => {
						setQuery(e.target.value);
						setActive(0);
					}}
					onKeyDown={onKeyDown}
					placeholder='Search pages and actions…'
					aria-label='Search pages and actions'
					aria-controls='command-results'
					aria-activedescendant={results[active] ? `cmd-${results[active].id}` : undefined}
					className='h-14 flex-1 bg-transparent text-[15px] text-fg placeholder:text-subtle focus:outline-none'
				/>
				<kbd className='hidden rounded-md border border-border bg-surface-2 px-1.5 py-0.5 text-[11px] font-semibold text-subtle md:inline'>
					Esc
				</kbd>
			</div>
			<ul
				id='command-results'
				role='listbox'
				aria-label='Results'
				className='max-h-[60vh] overflow-y-auto p-2'
			>
				{results.length === 0 && <li className='px-3 py-8 text-center text-sm text-muted'>Nothing found for “{query}”.</li>}
				{results.map((command, index) => {
					const showGroup = command.group !== lastGroup;
					lastGroup = command.group;
					const Icon = command.icon;
					return (
						<li
							key={command.id}
							role='presentation'
						>
							{showGroup && (
								<div className='px-3 pb-1 pt-3 text-[11px] font-bold uppercase tracking-wider text-subtle first:pt-1'>
									{command.group}
								</div>
							)}
							<div
								id={`cmd-${command.id}`}
								role='option'
								aria-selected={index === active}
								onMouseEnter={() => setActive(index)}
								onClick={command.run}
								className={cn("flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5", index === active && "bg-surface-2")}
							>
								<span className='grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary'>
									<Icon
										size={16}
										aria-hidden
									/>
								</span>
								<span className='min-w-0 flex-1'>
									<span className='block text-sm font-semibold text-fg'>{command.label}</span>
									{command.hint && <span className='block truncate text-xs text-muted'>{command.hint}</span>}
								</span>
								{index === active && (
									<CornerDownLeft
										size={15}
										aria-hidden
										className='text-subtle'
									/>
								)}
							</div>
						</li>
					);
				})}
			</ul>
		</ResponsiveDialog>
	);
}

export default CommandMenu;
