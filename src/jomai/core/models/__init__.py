"""Esquema de modelos de datos unificados de JOM.AI.

Importa desde aquí: ``from jomai.core.models import Task, Signal, ...``
"""

from .base import (
    ApprovalStatus,
    CountryCode,
    CurrencyCode,
    EngineName,
    Entity,
    JomModel,
    Level,
    Money,
    PriorityLevel,
    Score,
    TimeOfDayWindow,
    TimeRange,
    TimeZoneName,
    UserOwned,
    Weekday,
    YearMonth,
    utcnow,
)
from .communication import (
    Channel,
    Contact,
    DraftReply,
    IncomingMessage,
    MessageCategory,
    MessageClassification,
    Tone,
)
from .daily_life import (
    BlockKind,
    CalendarEvent,
    DayPlan,
    EventType,
    GroceryCategory,
    Ingredient,
    MealSlot,
    PlannedMeal,
    Recipe,
    RecurrenceRule,
    Reminder,
    RescheduleProposal,
    ScheduledBlock,
    ShoppingItem,
    ShoppingList,
    Task,
    TaskCategory,
    TaskStatus,
    Unit,
    UnscheduledTask,
    WeeklyMenu,
)
from .finance import (
    Budget,
    CategoryTotal,
    ExpenseCategory,
    ExchangeRate,
    ExpenseNature,
    GeneratedReport,
    MonthlySummary,
    RateSource,
    ReportRequest,
    ReportType,
    Transaction,
    TransactionDirection,
)
from .market import (
    Asset,
    AssetClass,
    Candle,
    CandlePattern,
    IndicatorSnapshot,
    PatternDetection,
    SignalDirection,
    Timeframe,
    TradeAlert,
    WatchlistItem,
)
from .orchestrator import (
    ActionType,
    DailyContext,
    EngineResult,
    OrchestratorAction,
    Signal,
    SignalType,
)
from .user import (
    Chronotype,
    DisconnectPreferences,
    EnergyCheckIn,
    RegionalSettings,
    SleepPreferences,
    User,
    WorkSchedule,
)
from .wellbeing import (
    AppBlockRule,
    AppCategory,
    AppUsage,
    DailyDeviceActivity,
    DevicePlatform,
    RuleOrigin,
    SleepAssessment,
    SleepQuality,
)
