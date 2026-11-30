from datetime import datetime, timezone
from typing import Optional, Any
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
import html
import re

NULL_EQUIVALENTS = {"null", "none", "undefined", "nil", "na", "n/a", "-", "--", ""}

def normalize_text_lower(v: Any) -> Optional[str]:
    """Clean string, filter out null/nil values, and convert to small letters (lowercase)."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    s_lower = s.lower()
    if s_lower in NULL_EQUIVALENTS:
        return None
    return s_lower

def normalize_city(v: Any) -> Optional[str]:
    """Clean city, filter out null/nil, convert to small letters, and standardize common variations."""
    cleaned = normalize_text_lower(v)
    if not cleaned:
        return None
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned in ("ahmadabad",):
        return "ahmedabad"
    return cleaned

def normalize_state(v: Any) -> Optional[str]:
    """Clean state, unescape HTML entities, convert to small letters, and standardize common variations."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    s = html.unescape(s).strip().lower()
    while "&amp;" in s:
        s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    if s in NULL_EQUIVALENTS:
        return None
    if s in ("chattisgarh",):
        return "chhattisgarh"
    if "jammu" in s and "kashmir" in s:
        return "jammu and kashmir"
    if "andaman" in s and "nicobar" in s:
        return "andaman and nicobar islands"
    if "dadra" in s and "nagar" in s:
        return "dadra and nagar haveli and daman and diu"
    if s in ("up", "uttar  pradesh"):
        return "uttar pradesh"
    if s in ("mp",):
        return "madhya pradesh"
    if s in ("mh",):
        return "maharashtra"
    if s in ("rajsthan",):
        return "rajasthan"
    if s in ("gujrat", "gujarat."):
        return "gujarat"
    if s in ("uttrakhand",):
        return "uttarakhand"
    if s in ("west bangal",):
        return "west bengal"
    if s in ("tamilnadu",):
        return "tamil nadu"
    return s

def normalize_pincode(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() in NULL_EQUIVALENTS:
        return None
    return s

def normalize_profile(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() in NULL_EQUIVALENTS:
        return None
    return s

def normalize_indian_phone(phone_input: str) -> str:
    """
    Normalizes Indian phone numbers to strictly format: +91XXXXXXXXXX
    - 10 digits (e.g. 9876543210) -> +919876543210
    - 11 digits starting with 0 (e.g. 09876543210) -> +919876543210
    - 12 digits starting with 91 (e.g. 919876543210 or +919876543210) -> +919876543210
    - 13 digits starting with 091 (e.g. 0919876543210) -> +919876543210
    - Spaces, hyphens, parentheses, and dots are removed.
    Raises ValueError if the phone number cannot be resolved to a valid 10-digit Indian number.
    """
    if not phone_input or not str(phone_input).strip():
        raise ValueError("Phone number is required.")

    raw = str(phone_input).strip()
    cleaned = re.sub(r"[\s\-\(\)\.]", "", raw)
    digits = re.sub(r"\D", "", cleaned)

    if len(digits) == 10:
        return f"+91{digits}"
    elif len(digits) == 11 and digits.startswith("0"):
        return f"+91{digits[1:]}"
    elif len(digits) == 12 and digits.startswith("91"):
        return f"+91{digits[2:]}"
    elif len(digits) == 13 and digits.startswith("091"):
        return f"+91{digits[3:]}"
    else:
        raise ValueError(
            f"Invalid phone number '{raw}'. Indian phone numbers must be 10 digits (e.g. 9876543210) or in format +91XXXXXXXXXX (e.g. +919876543210)."
        )

class CustomerBase(BaseModel):
    # Only phone is required; all other fields are optional
    phone: str = Field(..., description="Customer Indian phone number (Stored as +91XXXXXXXXXX, Unique)")
    profile: Optional[str] = Field(default=None, description="Profile URL, image link, or bio")
    name: Optional[str] = Field(default=None, description="Customer full name")
    email: Optional[str] = Field(default=None, description="Customer email address")
    address: Optional[str] = Field(default=None, description="Detailed address")
    landmark: Optional[str] = Field(default=None, description="Nearby landmark")
    pincode: Optional[str] = Field(default=None, description="Postal / Zip code")
    city: Optional[str] = Field(default=None, description="City")
    state: Optional[str] = Field(default=None, description="State")
    from_source: Optional[str] = Field(
        default="Customer",
        alias="from",
        description="Source/Platform where data was collected. Shows user name if submitted via User API Key.",
    )
    data: Optional[dict[str, Any]] = Field(
        default=None,
        description="Extra custom data stored as JSON (e.g. order details, tags, custom fields)",
    )

    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore"
    )

    @field_validator("data", mode="before")
    @classmethod
    def parse_json_data(cls, v: Any) -> Optional[dict[str, Any]]:
        if v is None:
            return None
        if isinstance(v, dict):
            return v
        if isinstance(v, str):
            v_str = v.strip()
            if not v_str:
                return None
            try:
                import json
                parsed = json.loads(v_str)
                if isinstance(parsed, dict):
                    return parsed
                return {"value": parsed}
            except Exception:
                return {"info": v_str}
        return None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_indian_phone(v)

    @field_validator("profile", mode="before")
    @classmethod
    def clean_profile(cls, v: Any) -> Optional[str]:
        return normalize_profile(v)

    @field_validator("name", "address", "landmark", mode="before")
    @classmethod
    def clean_text_fields(cls, v: Any) -> Optional[str]:
        return normalize_text_lower(v)

    @field_validator("city", mode="before")
    @classmethod
    def clean_city(cls, v: Any) -> Optional[str]:
        return normalize_city(v)

    @field_validator("state", mode="before")
    @classmethod
    def clean_state(cls, v: Any) -> Optional[str]:
        return normalize_state(v)

    @field_validator("pincode", mode="before")
    @classmethod
    def clean_pincode(cls, v: Any) -> Optional[str]:
        return normalize_pincode(v)

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, v: Any) -> Optional[str]:
        return normalize_text_lower(v)

class CustomerCreate(CustomerBase):
    pass

class CustomerUpdate(BaseModel):
    phone: Optional[str] = None
    profile: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    from_source: Optional[str] = Field(default=None, alias="from")
    data: Optional[dict[str, Any]] = Field(default=None, description="Extra custom data stored as JSON")

    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore"
    )

    @field_validator("data", mode="before")
    @classmethod
    def parse_json_data(cls, v: Any) -> Optional[dict[str, Any]]:
        if v is None:
            return None
        if isinstance(v, dict):
            return v
        if isinstance(v, str):
            v_str = v.strip()
            if not v_str:
                return None
            try:
                import json
                parsed = json.loads(v_str)
                if isinstance(parsed, dict):
                    return parsed
                return {"value": parsed}
            except Exception:
                return {"info": v_str}
        return None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and str(v).strip():
            return normalize_indian_phone(v)
        return None

    @field_validator("profile", mode="before")
    @classmethod
    def clean_profile(cls, v: Any) -> Optional[str]:
        return normalize_profile(v)

    @field_validator("name", "address", "landmark", mode="before")
    @classmethod
    def clean_text_fields(cls, v: Any) -> Optional[str]:
        return normalize_text_lower(v)

    @field_validator("city", mode="before")
    @classmethod
    def clean_city(cls, v: Any) -> Optional[str]:
        return normalize_city(v)

    @field_validator("state", mode="before")
    @classmethod
    def clean_state(cls, v: Any) -> Optional[str]:
        return normalize_state(v)

    @field_validator("pincode", mode="before")
    @classmethod
    def clean_pincode(cls, v: Any) -> Optional[str]:
        return normalize_pincode(v)

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, v: Any) -> Optional[str]:
        return normalize_text_lower(v)

def calculate_customer_percentage(customer_data: Any) -> int:
    """
    Calculate customer profile data completeness percentage (0 to 100%).
    Evaluates 10 core fields, each contributing 10%:
    1. phone (required)
    2. name
    3. email
    4. address
    5. landmark
    6. city
    7. state
    8. pincode
    9. profile (avatar image URL)
    10. from_source / from (platform source) or extra data
    """
    def _is_filled(val: Any) -> bool:
        if val is None:
            return False
        if isinstance(val, dict):
            return len(val) > 0
        s = str(val).strip().lower()
        return s not in ("", "none", "null", "nil", "-", "n/a", "undefined")

    if isinstance(customer_data, dict):
        get_val = lambda k: customer_data.get(k)
    else:
        get_val = lambda k: getattr(customer_data, k, None)

    filled = 0
    if _is_filled(get_val("phone")):
        filled += 1
    if _is_filled(get_val("name")):
        filled += 1
    if _is_filled(get_val("email")):
        filled += 1
    if _is_filled(get_val("address")):
        filled += 1
    if _is_filled(get_val("landmark")):
        filled += 1
    if _is_filled(get_val("city")):
        filled += 1
    if _is_filled(get_val("state")):
        filled += 1
    if _is_filled(get_val("pincode")):
        filled += 1
    if _is_filled(get_val("profile")):
        filled += 1

    src = get_val("from_source") or get_val("from")
    extra = get_val("data")
    if _is_filled(src) or _is_filled(extra):
        filled += 1

    return min(100, filled * 10)

class CustomerInDB(CustomerBase):
    id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: Optional[datetime] = None
    data_percentage: int = 0

    model_config = ConfigDict(
        populate_by_name=True,
        from_attributes=True
    )

    @model_validator(mode="after")
    def compute_data_percentage(self) -> "CustomerInDB":
        self.data_percentage = calculate_customer_percentage(self)
        return self

class CustomerResponse(BaseModel):
    success: bool = True
    message: str = "Success"
    data: Optional[CustomerInDB] = None

class PaginatedCustomersResponse(BaseModel):
    success: bool = True
    total: int
    page: int
    page_size: int
    total_pages: int
    items: list[CustomerInDB]

class DashboardStats(BaseModel):
    total_customers: int
    today_count: int
    this_week_count: int
    this_month_count: int
    sources_breakdown: dict[str, int]
    top_cities: list[dict[str, Any]]
    top_states: Optional[list[dict[str, Any]]] = Field(default_factory=list)
    chart_daily_labels: Optional[list[str]] = Field(default_factory=list)
    chart_daily_values: Optional[list[int]] = Field(default_factory=list)
    avg_data_percentage: Optional[int] = 0

# ================= USER / API KEY MODELS =================

class UserCreate(BaseModel):
    username: str = Field(..., description="Platform / User name (e.g. Shopify, Website-1, MobileApp, Rahul)")
    email: Optional[str] = Field(default=None, description="Optional contact email")
    notes: Optional[str] = Field(default=None, description="Optional platform notes or description")
    webhook_url: Optional[str] = Field(default=None, description="Webhook URL to receive customer data after submission")

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("User/Platform name cannot be empty.")
        return cleaned

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            return None
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise ValueError("Webhook URL must start with http:// or https://")
        return cleaned

class UserUpdate(BaseModel):
    username: Optional[str] = None
    email: Optional[str] = None
    notes: Optional[str] = None
    webhook_url: Optional[str] = None
    is_active: Optional[bool] = None

    model_config = ConfigDict(extra="ignore")

    @field_validator("webhook_url")
    @classmethod
    def validate_webhook_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            return None
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise ValueError("Webhook URL must start with http:// or https://")
        return cleaned

class UserInDB(BaseModel):
    id: str
    username: str
    email: Optional[str] = None
    notes: Optional[str] = None
    webhook_url: Optional[str] = None
    api_key: str
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_used_at: Optional[datetime] = None
    leads_count: int = 0

    model_config = ConfigDict(
        populate_by_name=True,
        from_attributes=True
    )

class UserResponse(BaseModel):
    success: bool = True
    message: str = "Success"
    data: Optional[UserInDB] = None

class UserListResponse(BaseModel):
    success: bool = True
    total: int
    users: list[UserInDB]
