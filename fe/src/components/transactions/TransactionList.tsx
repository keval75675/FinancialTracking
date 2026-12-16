import { ReactNode } from "react";
import { Copy, Merge, Pencil, Split, Trash2 } from "lucide-react";
import { categoryTone, categoryVisual } from "../../lib/categoryVisual";
import { formatDate, formatRelativeDay } from "../../lib/format";
import { formatCurrency } from "../../utils/format";
import { formatDisplayDate } from "../../utils/fixedDeposit";
import { ActionItem, ActionMenu } from "../ui/DropdownMenu";
import { Badge } from "../ui/Badge";
import { CategoryIcon } from "../ui/CategoryIcon";
import { DataTableColumn, SortOrder } from "../ui/DataTable";
import { InlineEdit } from "../ui/InlineEdit";
import { Money } from "../ui/Money";
import { ResponsiveList } from "../ui/ResponsiveList";
import SplitBadge from "./SplitBadge";
import RecurringBadge from "./RecurringBadge";

export interface TransactionRowHandlers {
	onEdit: (txn: any) => void;
	onClone: (txn: any) => void;
	onSplit: (txn: any) => void;
	onMerge: (txn: any) => void;
	onDelete: (txn: any) => void;
}

/** The "⋯" actions of one transaction (same on the table row and the phone card). */
export function transactionActions(txn: any, handlers: TransactionRowHandlers): ActionItem[] {
	return [
		{ label: "Edit", icon: Pencil, onSelect: () => handlers.onEdit(txn) },
		{
			label: "Clone",
			icon: Copy,
			title: txn.split_group_id ? "Clone the whole split transaction" : "Clone - add a copy of this transaction",
			onSelect: () => handlers.onClone(txn),
		},
		{
			label: "Split",
			icon: Split,
			title: txn.split_group_id ? "Split this part further" : "Split across categories",
			onSelect: () => handlers.onSplit(txn),
		},
		{
			label: "Unsplit",
			icon: Merge,
			title: "Merge all parts back into one transaction",
			hidden: !txn.split_group_id,
			onSelect: () => handlers.onMerge(txn),
		},
		{ label: "Delete", icon: Trash2, danger: true, separatorBefore: true, onSelect: () => handlers.onDelete(txn) },
	];
}

/** Split / recurring markers next to the description. */
export function TransactionBadges({ txn }: { txn: any }) {
	if (!txn.split_group_id && !txn.recurring_transaction_id) return null;
	return (
		<>
			{txn.split_group_id && (
				<SplitBadge
					count={txn.split_count}
					title={`Part of a transaction split ${txn.split_count} ways · Total ${formatCurrency(Number(txn.split_total))}`}
				/>
			)}
			{txn.recurring_transaction_id && (
				<RecurringBadge
					name={txn.recurring_transaction_name}
					title={`Added automatically by a recurring transaction for ${formatDisplayDate(txn.recurring_occurrence_date)}`}
				/>
			)}
		</>
	);
}

/** "Food › Groceries" */
const categoryText = (txn: any) => (txn.subcategory_name ? `${txn.category_name} › ${txn.subcategory_name}` : txn.category_name);

interface Props extends TransactionRowHandlers {
	rows: any[];
	loading: boolean;
	categories: any[];
	sort: { by: string; order: SortOrder };
	onSort: (key: string) => void;
	selected: number[];
	onSelect: (ids: number[]) => void;
	/** inline change of the category (table) */
	onCategoryChange: (txn: any, categoryId: string) => Promise<void>;
	/** nothing matches the filters */
	empty: ReactNode;
}

/** Transactions: a table on tablets / desktops, cards grouped by day on phones. */
export function TransactionList({ rows, loading, categories, sort, onSort, selected, onSelect, onCategoryChange, empty, ...handlers }: Props) {
	const columns: DataTableColumn<any>[] = [
		{
			key: "description",
			header: "Transaction",
			cell: (txn) => {
				const visual = categoryVisual(txn.category_name, txn.amount, txn.description);
				return (
					<div className='flex min-w-[220px] items-center gap-3'>
						<CategoryIcon
							icon={visual.icon}
							tone={visual.tone}
							size='sm'
						/>
						<div className='flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1'>
							<span
								className='max-w-[340px] truncate font-semibold text-fg'
								title={txn.description || undefined}
							>
								{txn.description || "—"}
							</span>
							<TransactionBadges txn={txn} />
						</div>
					</div>
				);
			},
		},
		{
			key: "category",
			header: "Category",
			cell: (txn) => (
				<InlineEdit
					type='select'
					label={`Category of ${txn.description || "transaction"}`}
					value={txn.category_id}
					options={categories.filter((c) => !txn.type_id || c.type_id === txn.type_id).map((c) => ({ value: c.id, label: c.name }))}
					emptyLabel='No category'
					display={
						txn.category_name ? (
							<Badge
								tone={categoryTone(txn.category_name)}
								className='max-w-[200px] truncate'
								title={categoryText(txn)}
							>
								{categoryText(txn)}
							</Badge>
						) : (
							<Badge tone='warning'>Set category</Badge>
						)
					}
					onSave={(value) => onCategoryChange(txn, value)}
				/>
			),
		},
		{
			key: "account",
			header: "Account",
			hideBelow: "lg",
			cell: (txn) => <span className='whitespace-nowrap text-muted'>{txn.account_name || "—"}</span>,
		},
		{
			key: "date",
			header: "Date",
			sortable: true,
			width: "130px",
			cell: (txn) => <span className='num whitespace-nowrap text-muted'>{formatDate(txn.txn_date)}</span>,
		},
		{
			key: "amount",
			header: "Amount",
			sortable: true,
			align: "right",
			width: "140px",
			cell: (txn) => (
				<Money
					value={txn.amount}
					tone='auto'
					sign='always'
					className='font-semibold'
				/>
			),
		},
	];

	const card = (txn: any) => {
		const visual = categoryVisual(txn.category_name, txn.amount, txn.description);
		return (
			<div className='flex items-center gap-3 px-4 py-3'>
				<CategoryIcon
					icon={visual.icon}
					tone={visual.tone}
				/>
				<button
					type='button'
					onClick={() => handlers.onEdit(txn)}
					className='min-w-0 flex-1 text-left'
				>
					<span className='block truncate text-[15px] font-semibold text-fg'>{txn.description || "—"}</span>
					<span className='block truncate text-[13px] text-muted'>
						{[txn.category_name || "No category", txn.account_name].filter(Boolean).join(" · ")}
					</span>
					{(txn.split_group_id || txn.recurring_transaction_id) && (
						<span className='mt-1 flex flex-wrap gap-1'>
							<TransactionBadges txn={txn} />
						</span>
					)}
				</button>
				<Money
					value={txn.amount}
					tone='auto'
					sign='always'
					className='text-[15px] font-semibold'
				/>
				<ActionMenu
					label={`Actions for ${txn.description || "transaction"}`}
					items={transactionActions(txn, handlers)}
					className='-mr-2 h-9 w-8'
				/>
			</div>
		);
	};

	return (
		<ResponsiveList
			data-testid='transaction-list'
			caption='Transactions'
			columns={columns}
			rows={rows}
			loading={loading}
			loadingRows={8}
			sort={sort}
			onSort={onSort}
			selection={{
				selected,
				onChange: (ids) => onSelect(ids as number[]),
				rowLabel: (txn: any) => `Select ${txn.description || "transaction"}`,
			}}
			rowActions={(txn) => (
				<ActionMenu
					label={`Actions for ${txn.description || "transaction"}`}
					items={transactionActions(txn, handlers)}
				/>
			)}
			empty={empty}
			renderCard={card}
			groupBy={(txn) => txn.txn_date}
			renderGroupHeader={(date, items) => {
				const total = items.reduce((sum, txn) => sum + (Number(txn.amount) || 0), 0);
				return (
					<div className='flex items-center justify-between text-[13px] font-semibold text-muted'>
						<span>{formatRelativeDay(date)}</span>
						<Money
							value={total}
							sign='always'
							className='text-xs font-semibold text-subtle'
						/>
					</div>
				);
			}}
		/>
	);
}
