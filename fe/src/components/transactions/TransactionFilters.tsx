import { useMemo, useState } from "react";
import dayjs from "dayjs";
import { Check, Search } from "lucide-react";
import { cn } from "../../lib/cn";
import { formatRange, PERIOD_LABELS, PeriodKey, rangeForPeriod } from "../../lib/dateRanges";
import { TransactionFilterValues, MasterData } from "../../hooks/useTransactions";
import { Button } from "../ui/Button";
import { DateInput } from "../ui/DateRangePicker";
import { FilterChip } from "../ui/FilterChip";
import { FormField } from "../ui/FormField";
import { Select } from "../ui/Select";

const PRESETS: PeriodKey[] = ["currentMonth", "previousMonth", "last3Months", "last6Months", "currentFY", "previousFY"];
const iso = (d: dayjs.Dayjs) => d.format("YYYY-MM-DD");

/** the month when the range is one whole month (or this month so far) - null otherwise */
export function monthOfRange(from: string, to: string, today: Date = new Date()): string | null {
	if (!from || !to) return null;
	const start = dayjs(from);
	if (!start.isValid() || start.date() !== 1) return null;
	const endOfMonth = iso(start.endOf("month"));
	const todayIso = iso(dayjs(today));
	const thisMonthSoFar = start.isSame(dayjs(today), "month") && to === todayIso;
	return to === endOfMonth || thisMonthSoFar ? start.format("YYYY-MM-01") : null;
}

/** the whole month of `month` (YYYY-MM-01); this month ends today, like the default filter */
export function monthRange(month: string, today: Date = new Date()) {
	const start = dayjs(month).startOf("month");
	const end = start.isSame(dayjs(today), "month") ? dayjs(today) : start.endOf("month");
	return { startDate: iso(start), endDate: iso(end) };
}

/** the range of a preset as list filters ("This month" = this month so far) */
export function presetRange(key: PeriodKey, today: Date = new Date()) {
	if (key === "currentMonth") return monthRange(iso(dayjs(today).startOf("month")), today);
	const range = rangeForPeriod(key, today);
	return { startDate: range.from, endDate: range.to };
}

/** the preset a range matches ("This month" also matches this month so far) */
export function presetOfRange(from: string, to: string, today: Date = new Date()): PeriodKey | null {
	if (!from || !to) return null;
	if (monthOfRange(from, to, today) && dayjs(from).isSame(dayjs(today), "month")) return "currentMonth";
	return (
		PRESETS.find((key) => {
			const range = rangeForPeriod(key, today);
			return range.from === from && range.to === to;
		}) ?? null
	);
}

/** "This month" / "1 Apr – 21 Nov 2025" / "" (no dates) */
export function describeRange(from: string, to: string, today: Date = new Date()) {
	if (!from && !to) return "";
	const preset = presetOfRange(from, to, today);
	return preset ? PERIOD_LABELS[preset] : formatRange(from, to);
}

interface Option {
	value: string;
	label: string;
}

/** Filter chip with a (searchable) list of options. */
function OptionChip({ label, value, options, onChange }: { label: string; value: string; options: Option[]; onChange: (value: string) => void }) {
	const [query, setQuery] = useState("");
	const selected = options.find((o) => o.value === value);
	const shown = useMemo(() => {
		const q = query.trim().toLowerCase();
		return q ? options.filter((o) => o.label.toLowerCase().includes(q)) : options;
	}, [options, query]);

	return (
		<FilterChip
			label={label}
			value={selected?.label}
			onClear={value ? () => onChange("") : undefined}
		>
			{(close) => (
				<div>
					{options.length > 8 && (
						<div className='relative mb-2'>
							<Search
								size={15}
								aria-hidden
								className='pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle'
							/>
							<input
								autoFocus
								value={query}
								onChange={(e) => setQuery(e.target.value)}
								placeholder={`Search ${label.toLowerCase()}…`}
								aria-label={`Search ${label.toLowerCase()}`}
								className='h-9 w-full rounded-lg border border-border bg-surface pl-9 pr-3 text-sm text-fg focus:border-primary focus:outline-none'
							/>
						</div>
					)}
					<div
						role='listbox'
						aria-label={label}
						className='max-h-64 overflow-y-auto'
					>
						{shown.length === 0 && <div className='px-3 py-2 text-sm text-muted'>No matches</div>}
						{shown.map((option) => (
							<button
								key={option.value}
								type='button'
								role='option'
								aria-selected={option.value === value}
								onClick={() => {
									onChange(option.value);
									setQuery("");
									close();
								}}
								className={cn(
									"flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-surface-2",
									option.value === value && "font-semibold text-primary",
								)}
							>
								<span className='truncate'>{option.label}</span>
								{option.value === value && (
									<Check
										size={15}
										aria-hidden
									/>
								)}
							</button>
						))}
					</div>
				</div>
			)}
		</FilterChip>
	);
}

/** Dates chip: presets and a custom range. */
function DateChip({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
	const [draftFrom, setDraftFrom] = useState(from);
	const [draftTo, setDraftTo] = useState(to);
	const preset = presetOfRange(from, to);
	const invalid = !!draftFrom && !!draftTo && draftFrom > draftTo;

	return (
		<FilterChip
			label='Dates'
			value={describeRange(from, to) || undefined}
			onClear={from || to ? () => onChange("", "") : undefined}
		>
			{(close) => (
				<div className='space-y-3'>
					<div
						role='listbox'
						aria-label='Date presets'
						className='grid grid-cols-2 gap-1'
					>
						{PRESETS.map((key) => (
							<button
								key={key}
								type='button'
								role='option'
								aria-selected={preset === key}
								onClick={() => {
									const range = presetRange(key);
									onChange(range.startDate, range.endDate);
									close();
								}}
								className={cn(
									"rounded-lg px-3 py-2 text-left text-[13px] hover:bg-surface-2",
									preset === key && "bg-primary/10 font-semibold text-primary hover:bg-primary/10",
								)}
							>
								{PERIOD_LABELS[key]}
							</button>
						))}
					</div>
					<div className='grid grid-cols-2 gap-2 border-t border-border pt-3'>
						<label className='text-xs font-semibold text-muted'>
							From
							<DateInput
								className='mt-1'
								value={draftFrom}
								onChange={(e) => setDraftFrom(e.target.value)}
							/>
						</label>
						<label className='text-xs font-semibold text-muted'>
							To
							<DateInput
								className='mt-1'
								value={draftTo}
								invalid={invalid}
								onChange={(e) => setDraftTo(e.target.value)}
							/>
						</label>
					</div>
					<Button
						size='sm'
						fullWidth
						disabled={invalid}
						onClick={() => {
							onChange(draftFrom, draftTo);
							close();
						}}
					>
						Apply dates
					</Button>
				</div>
			)}
		</FilterChip>
	);
}

interface Props {
	filters: TransactionFilterValues;
	master: MasterData;
	onChange: (changes: Partial<TransactionFilterValues>) => void;
}

const toOptions = (items: any[]): Option[] => items.map((x) => ({ value: String(x.id), label: x.name }));

const categoriesOf = (master: MasterData, typeId: string) =>
	typeId ? master.categories.filter((c) => String(c.type_id) === typeId) : master.categories;
const subCategoriesOf = (master: MasterData, categoryId: string) =>
	categoryId ? master.subCategories.filter((s) => String(s.category_id) === categoryId) : master.subCategories;

/** Desktop: Dates · Account · Category · Sub category chips (applied at once). */
export function TransactionFilterChips({ filters, master, onChange }: Props) {
	return (
		<>
			<DateChip
				key={`${filters.startDate}|${filters.endDate}`}
				from={filters.startDate}
				to={filters.endDate}
				onChange={(startDate, endDate) => onChange({ startDate, endDate })}
			/>
			<OptionChip
				label='Account'
				value={filters.accountId}
				options={toOptions(master.accounts)}
				onChange={(accountId) => onChange({ accountId })}
			/>
			<OptionChip
				label='Category'
				value={filters.categoryId}
				options={toOptions(categoriesOf(master, filters.typeId))}
				onChange={(categoryId) => onChange({ categoryId })}
			/>
			<OptionChip
				label='Sub category'
				value={filters.subCategoryId}
				options={toOptions(subCategoriesOf(master, filters.categoryId))}
				onChange={(subCategoryId) => onChange({ subCategoryId })}
			/>
		</>
	);
}

/** Phone: the same filters as a form in the filter sheet (applied at once). */
export function TransactionFilterForm({ filters, master, onChange }: Props) {
	const preset = presetOfRange(filters.startDate, filters.endDate);
	return (
		<>
			<FormField label='Period'>
				<Select
					value={preset || (filters.startDate || filters.endDate ? "custom" : "")}
					onChange={(e) => {
						const key = e.target.value as PeriodKey | "" | "custom";
						if (key === "") onChange({ startDate: "", endDate: "" });
						else if (key !== "custom") onChange(presetRange(key));
					}}
					options={[
						{ value: "", label: "Any date" },
						...PRESETS.map((key) => ({ value: key, label: PERIOD_LABELS[key] })),
						{ value: "custom", label: "Custom dates" },
					]}
				/>
			</FormField>
			<div className='grid grid-cols-2 gap-3'>
				<FormField label='From'>
					<DateInput
						value={filters.startDate}
						onChange={(e) => onChange({ startDate: e.target.value })}
					/>
				</FormField>
				<FormField label='To'>
					<DateInput
						value={filters.endDate}
						onChange={(e) => onChange({ endDate: e.target.value })}
					/>
				</FormField>
			</div>
			<FormField label='Type'>
				<Select
					value={filters.typeId}
					placeholder='All types'
					options={toOptions(master.types)}
					onChange={(e) => onChange({ typeId: e.target.value, categoryId: "", subCategoryId: "" })}
				/>
			</FormField>
			<FormField label='Account'>
				<Select
					value={filters.accountId}
					placeholder='All accounts'
					options={toOptions(master.accounts)}
					onChange={(e) => onChange({ accountId: e.target.value })}
				/>
			</FormField>
			<FormField label='Category'>
				<Select
					value={filters.categoryId}
					placeholder='All categories'
					options={toOptions(categoriesOf(master, filters.typeId))}
					onChange={(e) => onChange({ categoryId: e.target.value })}
				/>
			</FormField>
			<FormField label='Sub category'>
				<Select
					value={filters.subCategoryId}
					placeholder='All sub categories'
					options={toOptions(subCategoriesOf(master, filters.categoryId))}
					onChange={(e) => onChange({ subCategoryId: e.target.value })}
				/>
			</FormField>
		</>
	);
}

/** filters that are set, besides the dates and the search (badge on the phone "Filters" button) */
export const countActiveFilters = (filters: TransactionFilterValues) =>
	[filters.typeId, filters.accountId, filters.categoryId, filters.subCategoryId].filter(Boolean).length;
