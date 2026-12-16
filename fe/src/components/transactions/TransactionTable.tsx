import { ReactNode, useState } from "react";
import { useNavigate } from "react-router-dom";
import dayjs from "dayjs";
import { ArrowLeftRight, Download, Ellipsis, Pencil, Plus, Rows3, SearchX, Trash2, Upload } from "lucide-react";
import useTransactions, { ExportKind } from "../../hooks/useTransactions";
import { TransactionCloneSource } from "../../models/Transactions";
import { formatCurrency } from "../../utils/format";
import { cn } from "../../lib/cn";
import { PageHero, useShell } from "../shell";
import { HeroStat, MonthSwitcher, OverlapContent } from "../hero";
import {
	Button,
	Card,
	ConfirmDialog,
	DropdownMenu,
	DropdownMenuContent,
	DropdownMenuItem,
	DropdownMenuTrigger,
	EmptyState,
	FilterBar,
	Money,
	Pagination,
	SearchInput,
	SegmentedControl,
	SelectionBar,
} from "../ui";
import TransactionModal from "./TransactionModal";
import BulkUpdateModal from "./BulkUpdateModal";
import BulkTransactionModal from "./BulkTransactionModal";
import SplitTransactionModal from "./SplitTransactionModal";
import DeleteSplitPartDialog from "./DeleteSplitPartDialog";
import { TransactionList } from "./TransactionList";
import { countActiveFilters, describeRange, monthOfRange, monthRange, TransactionFilterChips, TransactionFilterForm } from "./TransactionFilters";

const EXPORTS: { kind: ExportKind; label: string }[] = [
	{ kind: "page", label: "This page" },
	{ kind: "filtered", label: "All matching transactions" },
	{ kind: "selected", label: "Selected transactions" },
];

/**
 * Transactions page (Option D): hero with money in / out of the dates, month switcher, search and the
 * page actions; type tabs and filter chips; table (desktop) or day-grouped cards (phone); row "⋯" menu
 * (edit, clone, split, unsplit, delete); bulk update / export / delete of the selection.
 */
export default function TransactionTable() {
	const navigate = useNavigate();
	const { isDesktop } = useShell();
	const tx = useTransactions();
	const { filters, setFilters, master } = tx;

	// dialogs
	const [modalOpen, setModalOpen] = useState(false);
	const [editData, setEditData] = useState<any>(null);
	const [cloneData, setCloneData] = useState<TransactionCloneSource | null>(null);
	const [bulkAddOpen, setBulkAddOpen] = useState(false);
	const [bulkUpdateOpen, setBulkUpdateOpen] = useState(false);
	const [splitTarget, setSplitTarget] = useState<any>(null);
	const [mergeTarget, setMergeTarget] = useState<any>(null);
	const [merging, setMerging] = useState(false);
	const [deleteTarget, setDeleteTarget] = useState<any>(null);
	const [deleteSplitTarget, setDeleteSplitTarget] = useState<any>(null);
	const [deleting, setDeleting] = useState(false);
	const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false);

	const openAdd = () => {
		setEditData(null);
		setCloneData(null);
		setModalOpen(true);
	};
	const openEdit = (txn: any) => {
		setEditData(txn);
		setCloneData(null);
		setModalOpen(true);
	};
	const openClone = async (txn: any) => {
		const source = await tx.cloneSource(txn);
		if (!source) return;
		setEditData(null);
		setCloneData(source);
		setModalOpen(true);
	};
	const askDelete = (txn: any) => (txn.split_group_id ? setDeleteSplitTarget(txn) : setDeleteTarget(txn));

	const runDelete = async (action: () => Promise<boolean>, close: () => void) => {
		setDeleting(true);
		const ok = await action();
		setDeleting(false);
		if (ok) close();
	};

	// -----------------------------
	// Header
	// -----------------------------
	const month = monthOfRange(filters.startDate, filters.endDate);
	const account = master.accounts.find((a) => String(a.id) === filters.accountId);
	const rangeText = describeRange(filters.startDate, filters.endDate) || "All dates";
	const subtitle = [month ? null : rangeText, account ? account.name : "All accounts"].filter(Boolean).join(" · ");
	const income = Number(tx.summary?.income) || 0;
	const expense = Number(tx.summary?.expense) || 0;
	const thisMonth = dayjs().format("YYYY-MM-01");
	const switcher = month && (
		<MonthSwitcher
			value={month}
			max={thisMonth}
			onChange={(value) => setFilters(monthRange(value))}
		/>
	);

	const exportMenu = (trigger: ReactNode) => (
		<DropdownMenu>
			<DropdownMenuTrigger asChild>{trigger}</DropdownMenuTrigger>
			<DropdownMenuContent>
				{EXPORTS.filter((x) => x.kind !== "selected" || tx.selectedIds.length > 0).map((x) => (
					<DropdownMenuItem
						key={x.kind}
						icon={Download}
						onSelect={() => tx.exportTransactions(x.kind)}
					>
						{x.label}
						{x.kind === "selected" ? ` (${tx.selectedIds.length})` : ""}
					</DropdownMenuItem>
				))}
			</DropdownMenuContent>
		</DropdownMenu>
	);

	const stats = tx.summary && (
		<>
			<HeroStat
				label='Money in'
				value={
					<Money
						value={income}
						sign='always'
					/>
				}
				valueTone='pos'
			/>
			<HeroStat
				label='Money out'
				value={<Money value={-expense} />}
				valueTone='neg'
			/>
			<HeroStat
				label='Net'
				value={
					<Money
						value={income - expense}
						sign='always'
					/>
				}
			/>
		</>
	);

	const search = (
		<SearchInput
			value={filters.search}
			onValueChange={(value) => setFilters({ search: value })}
			placeholder='Search by description…'
			aria-label='Search transactions'
		/>
	);

	const typeTabs = (
		<SegmentedControl
			label='Transaction type'
			value={filters.typeId}
			onChange={(typeId) => setFilters({ typeId, categoryId: "", subCategoryId: "" })}
			options={[{ value: "", label: "All" }, ...master.types.map((t) => ({ value: String(t.id), label: t.name }))]}
			className='max-w-full overflow-x-auto'
		/>
	);

	const hasFilters = countActiveFilters(filters) > 0 || !!filters.search;

	return (
		<div className='min-w-0'>
			<PageHero
				title='Transactions'
				subtitle={subtitle}
				stats={stats}
				actions={
					<div className='flex flex-col items-end gap-4'>
						{switcher}
						<div className='flex flex-wrap justify-end gap-2'>
							<Button
								variant='glass'
								onClick={() => navigate("/import")}
								leftIcon={
									<Upload
										size={16}
										aria-hidden
									/>
								}
							>
								Import
							</Button>
							{exportMenu(
								<Button
									variant='glass'
									leftIcon={
										<Download
											size={16}
											aria-hidden
										/>
									}
								>
									Export
								</Button>,
							)}
							<Button
								variant='glass'
								onClick={() => setBulkAddOpen(true)}
								leftIcon={
									<Rows3
										size={16}
										aria-hidden
									/>
								}
							>
								Bulk add
							</Button>
							<Button
								variant='white'
								onClick={openAdd}
								leftIcon={
									<Plus
										size={16}
										aria-hidden
									/>
								}
							>
								Add transaction
							</Button>
						</div>
					</div>
				}
				overlap='md'
				mobileSummary={
					<div className='space-y-4'>
						{switcher}
						{!month && <div className='text-center text-sm font-semibold text-hero-fg/85'>{rangeText}</div>}
						{tx.summary && (
							<div className='grid grid-cols-2 gap-3'>
								<div className='rounded-2xl bg-white/10 px-4 py-3 ring-1 ring-white/10'>
									<div className='text-xs text-hero-fg/75'>Money in</div>
									<Money
										value={income}
										sign='always'
										compact
										className='mt-0.5 block font-display text-xl font-semibold text-hero-pos'
									/>
								</div>
								<div className='rounded-2xl bg-white/10 px-4 py-3 ring-1 ring-white/10'>
									<div className='text-xs text-hero-fg/75'>Money out</div>
									<Money
										value={-expense}
										compact
										className='mt-0.5 block font-display text-xl font-semibold text-hero-neg'
									/>
								</div>
							</div>
						)}
					</div>
				}
			>
				{search}
			</PageHero>

			<OverlapContent
				amount='md'
				className={cn(!isDesktop && "mt-4 px-4")}
			>
				{!isDesktop && (
					<div className='mb-3 space-y-3'>
						<FilterBar
							search={search}
							breakpoint='lg'
							sheet={
								<TransactionFilterForm
									filters={filters}
									master={master}
									onChange={setFilters}
								/>
							}
							activeCount={countActiveFilters(filters)}
							onClearAll={tx.resetFilters}
							sheetApplyText='Show transactions'
							actions={
								<DropdownMenu>
									<DropdownMenuTrigger asChild>
										<button
											type='button'
											aria-label='More actions'
											className='grid h-11 w-11 place-items-center rounded-xl border border-border bg-surface text-fg'
										>
											<Ellipsis size={18} />
										</button>
									</DropdownMenuTrigger>
									<DropdownMenuContent>
										<DropdownMenuItem
											icon={Upload}
											onSelect={() => navigate("/import")}
										>
											Import
										</DropdownMenuItem>
										<DropdownMenuItem
											icon={Rows3}
											onSelect={() => setBulkAddOpen(true)}
										>
											Bulk add
										</DropdownMenuItem>
										<DropdownMenuItem
											icon={Download}
											onSelect={() => tx.exportTransactions("filtered")}
										>
											Export
										</DropdownMenuItem>
									</DropdownMenuContent>
								</DropdownMenu>
							}
						/>
						<div className='scrollbar-none -mx-4 overflow-x-auto px-4'>{typeTabs}</div>
					</div>
				)}

				<Card
					padding='none'
					className={cn(!isDesktop && "border-0 bg-transparent shadow-none md:border md:bg-surface md:shadow-card")}
				>
					{isDesktop && (
						<div className='flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3'>
							{typeTabs}
							<FilterBar
								chips={
									<TransactionFilterChips
										filters={filters}
										master={master}
										onChange={setFilters}
									/>
								}
								activeCount={countActiveFilters(filters) + (filters.search ? 1 : 0)}
								onClearAll={tx.resetFilters}
								breakpoint='md'
								className='justify-end'
							/>
						</div>
					)}

					<TransactionList
						rows={tx.transactions}
						loading={tx.loading}
						categories={master.categories}
						sort={{ by: tx.sortBy, order: tx.sortOrder === "asc" ? "asc" : "desc" }}
						onSort={tx.toggleSort}
						selected={tx.selectedIds}
						onSelect={tx.setSelectedIds}
						onCategoryChange={(txn, categoryId) => tx.updateCell(txn, { category_id: categoryId, subcategory_id: "" })}
						onEdit={openEdit}
						onClone={openClone}
						onSplit={setSplitTarget}
						onMerge={setMergeTarget}
						onDelete={askDelete}
						empty={
							<EmptyState
								bordered={false}
								icon={hasFilters ? SearchX : ArrowLeftRight}
								title={hasFilters ? "No transactions match" : "No transactions in these dates"}
								description={
									hasFilters ? "Try another search or clear the filters." : "Add one, import a bank statement or pick other dates."
								}
								action={
									hasFilters ? (
										<Button
											variant='secondary'
											onClick={tx.resetFilters}
										>
											Clear filters
										</Button>
									) : (
										<Button
											onClick={openAdd}
											leftIcon={
												<Plus
													size={16}
													aria-hidden
												/>
											}
										>
											Add transaction
										</Button>
									)
								}
							/>
						}
					/>

					{tx.transactions.length > 0 && (
						<Pagination
							page={tx.page}
							totalPages={tx.totalPages}
							totalRecords={tx.totalRecords}
							pageSize={tx.pageSize}
							onPageChange={tx.setPage}
							onPageSizeChange={tx.setPageSize}
							recordLabel='transactions'
							className={cn(isDesktop ? "border-t border-border" : "px-0 md:border-t md:border-border md:px-4")}
						/>
					)}
				</Card>
			</OverlapContent>

			<SelectionBar
				count={tx.selectedIds.length}
				onClear={() => tx.setSelectedIds([])}
			>
				<SelectionBar.Action
					icon={
						<Pencil
							size={15}
							aria-hidden
						/>
					}
					onClick={() => setBulkUpdateOpen(true)}
				>
					Bulk update
				</SelectionBar.Action>
				<SelectionBar.Action
					icon={
						<Download
							size={15}
							aria-hidden
						/>
					}
					onClick={() => tx.exportTransactions("selected")}
				>
					Export
				</SelectionBar.Action>
				<SelectionBar.Action
					danger
					icon={
						<Trash2
							size={15}
							aria-hidden
						/>
					}
					onClick={() => setBulkDeleteOpen(true)}
				>
					Delete
				</SelectionBar.Action>
			</SelectionBar>

			{/* DIALOGS */}
			<TransactionModal
				open={modalOpen}
				onClose={() => {
					setModalOpen(false);
					setCloneData(null);
				}}
				onSaved={tx.refresh}
				editData={editData}
				cloneFrom={cloneData}
				types={master.types}
				categories={master.categories}
				subCategories={master.subCategories}
				accounts={master.accounts}
			/>
			<BulkUpdateModal
				open={bulkUpdateOpen}
				onClose={() => setBulkUpdateOpen(false)}
				selectedIds={tx.selectedIds}
				onSuccess={() => {
					tx.setSelectedIds([]);
					tx.refresh();
				}}
				types={master.types}
				categories={master.categories}
				subCategories={master.subCategories}
				accounts={master.accounts}
			/>
			<BulkTransactionModal
				open={bulkAddOpen}
				onClose={() => setBulkAddOpen(false)}
				onSaved={tx.refresh}
			/>
			<SplitTransactionModal
				open={!!splitTarget}
				transaction={splitTarget ? { ...splitTarget, amount: Number(splitTarget.amount) } : null}
				categories={master.categories}
				subCategories={master.subCategories}
				onClose={() => setSplitTarget(null)}
				onApply={async (splits) => {
					if (await tx.split(splitTarget, splits)) setSplitTarget(null);
				}}
			/>
			<DeleteSplitPartDialog
				open={!!deleteSplitTarget}
				transaction={deleteSplitTarget}
				loading={deleting}
				onDeletePart={() =>
					runDelete(
						() => tx.deleteSplit(deleteSplitTarget, "part"),
						() => setDeleteSplitTarget(null),
					)
				}
				onDeleteGroup={() =>
					runDelete(
						() => tx.deleteSplit(deleteSplitTarget, "group"),
						() => setDeleteSplitTarget(null),
					)
				}
				onCancel={() => setDeleteSplitTarget(null)}
			/>
			<ConfirmDialog
				open={!!deleteTarget}
				title='Delete transaction?'
				message={
					deleteTarget && (
						<>
							<span className='font-semibold'>{deleteTarget.description || "This transaction"}</span> of{" "}
							<span className='font-semibold'>{formatCurrency(Number(deleteTarget.amount))}</span> will be deleted. This cannot be
							undone.
						</>
					)
				}
				confirmText='Delete'
				variant='danger'
				loading={deleting}
				onConfirm={() =>
					runDelete(
						() => tx.deleteTransaction(deleteTarget),
						() => setDeleteTarget(null),
					)
				}
				onCancel={() => setDeleteTarget(null)}
			/>
			<ConfirmDialog
				open={bulkDeleteOpen}
				title={`Delete ${tx.selectedIds.length} transactions?`}
				message='The selected transactions will be deleted. This cannot be undone.'
				confirmText='Delete'
				variant='danger'
				loading={deleting}
				onConfirm={() => runDelete(tx.bulkDelete, () => setBulkDeleteOpen(false))}
				onCancel={() => setBulkDeleteOpen(false)}
			/>
			<ConfirmDialog
				open={!!mergeTarget}
				title='Merge split transaction'
				message={
					mergeTarget && (
						<>
							All <span className='font-semibold'>{mergeTarget.split_count}</span> parts of this split will be merged back into a single
							transaction of <span className='font-semibold'>{formatCurrency(Number(mergeTarget.split_total))}</span>. The category of
							the oldest part is kept.
						</>
					)
				}
				confirmText='Merge'
				loading={merging}
				onConfirm={async () => {
					setMerging(true);
					const ok = await tx.merge(mergeTarget);
					setMerging(false);
					if (ok) setMergeTarget(null);
				}}
				onCancel={() => setMergeTarget(null)}
			/>
		</div>
	);
}
