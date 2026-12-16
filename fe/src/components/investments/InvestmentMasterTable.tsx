import { ChartLine, IndianRupee, Pencil, Trash2 } from "lucide-react";
import { InvestmentMaster } from "../../models/investmentMaster";
import { getInvestmentTypeLabel } from "../../utils/investment";
import {
	canSetManualPrice,
	describePlan,
	formatDayChange,
	formatPrice,
	getPriceTone,
	isMarketPricedType,
	priceToneClass,
} from "../../utils/marketData";
import { formatDisplayDate } from "../../utils/fixedDeposit";
import { cn } from "../../lib/cn";
import { Badge } from "../ui/Badge";
import { DataTableColumn, SortOrder } from "../ui/DataTable";
import { ActionMenu } from "../ui/DropdownMenu";
import { ResponsiveList } from "../ui/ResponsiveList";
import { DataSourceBadge, NoPriceBadge } from "./market-data/MarketDataBadges";

export interface InvestmentMasterHandlers {
	onChart: (investment: InvestmentMaster) => void;
	onEdit: (investment: InvestmentMaster) => void;
	onSetPrice: (investment: InvestmentMaster) => void;
	onDelete: (investment: InvestmentMaster) => void;
}

interface Props extends InvestmentMasterHandlers {
	items: InvestmentMaster[];
	loading?: boolean;
	sort: { by: string; order: SortOrder };
	onSort: (key: string) => void;
	/** shown when there are no rows */
	empty: React.ReactNode;
}

/** The "⋯" menu of an investment */
export function InvestmentMasterActions({
	investment,
	onChart,
	onEdit,
	onSetPrice,
	onDelete,
	className,
}: InvestmentMasterHandlers & { investment: InvestmentMaster; className?: string }) {
	return (
		<ActionMenu
			label={`Actions for ${investment.name}`}
			className={className}
			items={[
				{
					label: "Price chart",
					ariaLabel: `Price chart of ${investment.name}`,
					icon: ChartLine,
					hidden: !isMarketPricedType(investment.investment_type),
					onSelect: () => onChart(investment),
				},
				{
					label: "Set price",
					ariaLabel: `Set price of ${investment.name}`,
					icon: IndianRupee,
					hidden: !canSetManualPrice(investment),
					onSelect: () => onSetPrice(investment),
				},
				{ label: "Edit", ariaLabel: `Edit ${investment.name}`, icon: Pencil, onSelect: () => onEdit(investment) },
				{
					label: "Delete",
					ariaLabel: `Delete ${investment.name}`,
					icon: Trash2,
					danger: true,
					separatorBefore: true,
					onSelect: () => onDelete(investment),
				},
			]}
		/>
	);
}

function LatestPrice({ row, align = "left" }: { row: InvestmentMaster; align?: "left" | "right" }) {
	if (!isMarketPricedType(row.investment_type)) return <span className='text-xs text-subtle'>On the holding</span>;
	if (row.last_price === null || row.last_price === undefined) return <NoPriceBadge />;
	const change = formatDayChange(row.day_change, row.day_change_percentage);
	return (
		<div
			data-testid='latest-price'
			className={cn("whitespace-nowrap", align === "right" && "text-right")}
		>
			<div className='num font-semibold text-fg'>{formatPrice(row.last_price)}</div>
			{change && <div className={cn("num text-xs", priceToneClass[getPriceTone(row.day_change)])}>{change}</div>}
			<div className='num text-xs text-muted'>{formatDisplayDate(row.last_price_date)}</div>
		</div>
	);
}

const listings = (row: InvestmentMaster) =>
	[row.nse_symbol && `NSE ${row.nse_symbol}`, row.bse_code && `BSE ${row.bse_code}`].filter(Boolean).join(" · ");

/** Funds, stocks, gold and schemes: a table sorted by the API on wide screens, compact rows on phones. */
export default function InvestmentMasterTable({ items, loading, sort, onSort, empty, ...handlers }: Props) {
	const columns: DataTableColumn<InvestmentMaster>[] = [
		{
			key: "name",
			header: "Name",
			sortable: true,
			cell: (row) => (
				<div className='min-w-[220px]'>
					<div className='font-semibold text-fg'>{row.name}</div>
					<div className='text-xs text-muted'>{[row.amc_name, describePlan(row), row.isin].filter(Boolean).join(" · ")}</div>
				</div>
			),
		},
		{
			key: "investment_type",
			header: "Type",
			sortable: true,
			cell: (row) => <Badge>{getInvestmentTypeLabel(row.investment_type)}</Badge>,
		},
		{
			key: "code",
			header: "Code",
			sortable: true,
			hideBelow: "lg",
			cell: (row) => (
				<div>
					<div className='num font-medium text-fg'>{row.code}</div>
					{listings(row) && <div className='text-xs text-muted'>{listings(row)}</div>}
				</div>
			),
		},
		{
			key: "category",
			header: "Category / Sector",
			sortable: true,
			hideBelow: "xl",
			cell: (row) => <span className='text-muted'>{row.category || row.sector || "-"}</span>,
		},
		{
			key: "last_price",
			header: "Latest Price",
			sortable: true,
			align: "right",
			cell: (row) => (
				<LatestPrice
					row={row}
					align='right'
				/>
			),
		},
		{ key: "data_source", header: "Source", sortable: true, hideBelow: "lg", cell: (row) => <DataSourceBadge source={row.data_source} /> },
		{
			key: "is_active",
			header: "Status",
			cell: (row) => (
				<Badge
					tone={row.is_active ? "success" : "danger"}
					dot
				>
					{row.is_active ? "Active" : "Inactive"}
				</Badge>
			),
		},
	];

	return (
		<ResponsiveList
			caption='Investments'
			columns={columns}
			rows={items}
			getRowId={(row) => row.id}
			loading={loading}
			sort={sort}
			onSort={onSort}
			empty={empty}
			data-testid='investment-master-table'
			flush
			rowActions={(row) => (
				<InvestmentMasterActions
					investment={row}
					{...handlers}
				/>
			)}
			renderCard={(row) => (
				<div className='flex items-center gap-3 px-4 py-3'>
					<div className='min-w-0 flex-1'>
						<div className='line-clamp-2 text-sm font-semibold text-fg'>{row.name}</div>
						<div className='mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-muted'>
							<span>{getInvestmentTypeLabel(row.investment_type)}</span>
							<span className='num'>{row.code}</span>
							{!row.is_active && <span className='font-semibold text-danger'>Inactive</span>}
						</div>
					</div>
					<LatestPrice
						row={row}
						align='right'
					/>
					<InvestmentMasterActions
						investment={row}
						{...handlers}
						className='-mr-2'
					/>
				</div>
			)}
		/>
	);
}
