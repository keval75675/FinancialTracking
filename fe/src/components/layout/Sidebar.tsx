import {
	LogOut,
	BriefcaseBusiness,
	Landmark,
	Database,
	PieChart,
	LayoutDashboard,
	Receipt,
	Upload,
	Wallet,
	Layers,
	FolderTree,
	Tags,
	ChevronDown,
	ChevronRight,
	DollarSign,
	PiggyBank,
	Repeat,
	Target,
	HandCoins,
	Gauge,
	ShieldCheck,
} from "lucide-react";

import { NavLink, useLocation, useNavigate } from "react-router-dom";
import API from "../../services/api";
import { clearSession } from "../../utils/session";
import { useState } from "react";
import { INVESTMENTS_TAB_LINK, OVERVIEW_TAB_PARAM } from "../../constants/financialOverview";

export default function Sidebar() {
	const navigate = useNavigate();
	const location = useLocation();
	// the investments dashboard is the Investments tab of the financial overview
	const investmentsTabActive = location.pathname === "/overview" && new URLSearchParams(location.search).get(OVERVIEW_TAB_PARAM) === "investments";
	const [moneyOpen, setMoneyOpen] = useState(true);
	const [settingsOpen, setSettingsOpen] = useState(true);
	const logout = async () => {
		try {
			await API.post("/auth/logout", {
				refresh_token: localStorage.getItem("refresh_token"),
			});
		} catch {
			// signed out locally even when the server call fails
		} finally {
			clearSession();
			navigate("/login");
		}
	};

	const menuClass = ({ isActive }: any) =>
		`flex items-center gap-3 px-3 py-2 rounded-lg transition ${isActive ? "bg-blue-600 text-white" : "hover:bg-gray-100 text-gray-700"}`;

	return (
		<aside className='w-64 bg-white border-r h-screen flex flex-col'>
			{/* Header */}

			<div className='p-5 border-b'>
				<h1 className='text-xl font-bold text-blue-600'>Finance Tracker</h1>

				<p className='text-sm text-gray-500'>Personal Finance</p>
			</div>

			{/* Menu */}

			<div className='flex-1 overflow-y-auto p-3'>
				{/* Money */}

				{/* Money */}

				<div className='mb-6'>
					<button
						onClick={() => setMoneyOpen(!moneyOpen)}
						className='w-full flex items-center justify-between text-xs text-gray-400 uppercase mb-2 hover:text-gray-600'
					>
						<div className='flex items-center gap-2'>
							<DollarSign size={14} />
							<span>Money</span>
						</div>

						{moneyOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
					</button>

					{moneyOpen && (
						<nav className='flex flex-col gap-1'>
							<NavLink
								to='/'
								className={menuClass}
							>
								<LayoutDashboard size={18} />
								Dashboard
							</NavLink>

							<NavLink
								to='/overview'
								className={menuClass}
							>
								<Gauge size={18} />
								Financial Overview
							</NavLink>

							<NavLink
								to='/transactions'
								className={menuClass}
							>
								<Receipt size={18} />
								Transactions
							</NavLink>

							<NavLink
								to='/recurring-transactions'
								className={menuClass}
							>
								<Repeat size={18} />
								Recurring
							</NavLink>

							<NavLink
								to='/budgets'
								className={menuClass}
							>
								<Target size={18} />
								Budgets
							</NavLink>

							<NavLink
								to='/liabilities'
								className={menuClass}
							>
								<HandCoins size={18} />
								Liabilities
							</NavLink>

							<NavLink
								to='/import'
								className={menuClass}
							>
								<Upload size={18} />
								Import
							</NavLink>

							<NavLink
								to='/settings/accounts'
								className={menuClass}
							>
								<Wallet size={18} />
								Accounts
							</NavLink>

							{/* Settings */}

							<div className='ml-2'>
								<button
									onClick={() => setSettingsOpen(!settingsOpen)}
									className='w-full flex items-center justify-between px-3 py-2 rounded-lg text-gray-700 hover:bg-gray-100'
								>
									<div className='flex items-center gap-3'>
										<Layers size={18} />
										<span>Settings</span>
									</div>

									{settingsOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
								</button>

								{settingsOpen && (
									<div className='ml-5 mt-1 flex flex-col gap-1 border-l border-gray-200 pl-3'>
										<NavLink
											to='/settings/types'
											className={menuClass}
										>
											<Layers size={16} />
											Types
										</NavLink>

										<NavLink
											to='/settings/categories'
											className={menuClass}
										>
											<FolderTree size={16} />
											Categories
										</NavLink>

										<NavLink
											to='/settings/subcategories'
											className={menuClass}
										>
											<Tags size={16} />
											Sub Categories
										</NavLink>
									</div>
								)}
							</div>
						</nav>
					)}
				</div>

				{/* Investments */}

				<div className='mb-6'>
					<div className='text-xs text-gray-400 uppercase mb-2'>Investments</div>

					<nav className='flex flex-col gap-1'>
						<NavLink
							to={INVESTMENTS_TAB_LINK}
							className={() => menuClass({ isActive: investmentsTabActive })}
						>
							<PieChart size={18} />
							Dashboard
						</NavLink>

						<NavLink
							to='/investment-accounts'
							className={menuClass}
						>
							<Landmark size={18} />
							Investment Accounts
						</NavLink>

						<NavLink
							to='/investments'
							className={menuClass}
						>
							<Database size={18} />
							Investment Master
						</NavLink>

						<NavLink
							to='/investment-holdings'
							className={menuClass}
						>
							<BriefcaseBusiness size={18} />
							Holdings
						</NavLink>

						<NavLink
							to='/fixed-deposits'
							className={menuClass}
						>
							<PiggyBank size={18} />
							Fixed Deposits
						</NavLink>

						<NavLink
							to='/provident-funds'
							className={menuClass}
						>
							<ShieldCheck size={18} />
							PF / PPF
						</NavLink>
					</nav>
				</div>

				{/* Reports */}

				{/* <div className='mb-6'>
					<div className='text-xs text-gray-400 uppercase mb-2'>Reports</div>

					<nav className='flex flex-col gap-1'>
						<NavLink
							to='/reports/monthly'
							className={menuClass}
						>
							<BarChart3 size={18} />
							Expense Reports
						</NavLink>

						<NavLink
							to='/reports/investments'
							className={menuClass}
						>
							<LineChart size={18} />
							Investment Reports
						</NavLink>

						<NavLink
							to='/reports/net-worth'
							className={menuClass}
						>
							<PieChart size={18} />
							Net Worth
						</NavLink>
					</nav>
				</div> */}

				{/* Settings */}
			</div>

			<div className='border-t p-3'>
				<button
					onClick={logout}
					className='w-full flex items-center gap-3 px-3 py-2 rounded-lg text-red-600 hover:bg-red-50'
				>
					<LogOut size={18} />
					Logout
				</button>
			</div>
		</aside>
	);
}
