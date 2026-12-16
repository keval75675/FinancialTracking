import { useNavigate } from "react-router-dom";
import { BriefcaseBusiness, RefreshCw } from "lucide-react";
import useInvestmentOverview from "../../hooks/useInvestmentOverview";
import InvestmentsTab from "../../components/financial-overview/investments/InvestmentsTab";
import AssetAllocationCard from "../../components/financial-overview/investments/AssetAllocationCard";
import ValueByAssetCard from "../../components/financial-overview/investments/ValueByAssetCard";
import { hasInvestments } from "../../utils/investmentOverview";
import { pluralize } from "../../utils/liability";
import { formatDate, formatPercent } from "../../lib/format";
import { PageLayout } from "../../components/shell";
import { HeroStat } from "../../components/hero";
import { Button, Money } from "../../components/ui";

/**
 * Portfolio (/portfolio, Wealth ▾ Portfolio): value, invested and gain of every investment - funds, stocks,
 * gold, saving schemes, FDs and provident funds - with the allocation, the holdings and the maturities.
 */
export default function PortfolioPage() {
	const navigate = useNavigate();
	const overview = useInvestmentOverview(true);
	const data = overview.data;
	const summary = data?.summary;
	const gain = Number(summary?.total_gain) || 0;
	const positions = summary
		? [
				pluralize(summary.holdings_count, "holding"),
				pluralize(summary.fixed_deposits_count, "FD"),
				summary.provident_funds_count ? pluralize(summary.provident_funds_count, "PF account") : "",
			]
				.filter(Boolean)
				.join(" · ")
		: "";

	return (
		<PageLayout
			title='Portfolio'
			subtitle={data?.prices_as_of ? `Prices as of ${formatDate(data.prices_as_of)}` : "Your investments as of today"}
			stats={
				summary && (
					<>
						<HeroStat
							label='Current value'
							size='lg'
							value={<Money value={summary.total_value} />}
							change={positions}
						/>
						<HeroStat
							label='Invested'
							value={<Money value={summary.total_invested} />}
						/>
						<HeroStat
							label='Total gain'
							value={
								<Money
									value={summary.total_gain}
									sign='always'
								/>
							}
							valueTone={gain < 0 ? "neg" : "pos"}
							change={
								summary.gain_percentage === null || summary.gain_percentage === undefined
									? undefined
									: formatPercent(summary.gain_percentage, { sign: "always" })
							}
							changeTone={gain < 0 ? "neg" : "pos"}
						/>
					</>
				)
			}
			actions={
				<>
					<Button
						variant='glass'
						onClick={() => overview.reload()}
						disabled={overview.loading}
						leftIcon={
							<RefreshCw
								size={16}
								aria-hidden
								className={overview.loading ? "animate-spin" : ""}
							/>
						}
					>
						Refresh
					</Button>
					<Button
						variant='white'
						onClick={() => navigate("/investment-holdings")}
						leftIcon={
							<BriefcaseBusiness
								size={16}
								aria-hidden
							/>
						}
					>
						Holdings
					</Button>
				</>
			}
		>
			<div className='grid grid-cols-[minmax(0,1fr)] gap-4 md:gap-5'>
				{data && hasInvestments(data) && (
					<div className='grid grid-cols-1 gap-4 md:gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]'>
						<ValueByAssetCard allocation={data.allocation} />
						<AssetAllocationCard allocation={data.allocation} />
					</div>
				)}
				<InvestmentsTab
					compact
					loading={overview.loading}
					data={data}
					error={overview.error}
					onRetry={overview.reload}
				/>
			</div>
		</PageLayout>
	);
}
