"""Admin schemas for user and role management."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.enums import DiagnosisOutcome
from app.schemas.diagnosis import AnswerType, DiagnosisResultDTO, DiseaseRef

# ============================================================================
# User Management Schemas
# ============================================================================

class UserResponse(BaseModel):
    """User account information for admin view."""
    
    id: int
    username: str
    email: str
    role: str
    role_id: int
    is_active: bool
    created_at: datetime


class PaginatedUsersResponse(BaseModel):
    """Paginated list of users."""
    
    items: list[UserResponse]
    total: int
    page: int
    size: int


class UpdateUserRequest(BaseModel):
    """Request to update user account."""
    
    role_id: int | None = None
    is_active: bool | None = None


# ============================================================================
# Role & Permission Schemas
# ============================================================================

class RoleResponse(BaseModel):
    """Role information."""
    
    id: int
    name: str
    description: str | None = None
    permissions: list[str] = Field(default_factory=list)


class RoleListResponse(BaseModel):
    """All roles with full permission list."""
    
    items: list[RoleResponse]
    permissions: list[PermissionDetail]


class PermissionDetail(BaseModel):
    """Permission with granted status."""
    
    code: str
    description: str
    granted: bool


class RolePermissionsResponse(BaseModel):
    """Role with all permissions and their grant status."""
    
    role_id: int
    role_name: str
    permissions: list[PermissionDetail]


class RolePermissionsRequest(BaseModel):
    """Request to update role permissions."""
    
    permission_codes: list[str] = Field(default_factory=list)


# ============================================================================
# Ruleset Schemas
# ============================================================================

class RulesetResponse(BaseModel):
    """Diagnostic ruleset version."""
    
    id: int
    version: str
    algorithm: str
    parameters: dict[str, Any]
    is_active: bool
    published_at: datetime | None = None
    published_by: str | None = None


class RulesetActivateRequest(BaseModel):
    """Request to activate a ruleset (no body needed, just the endpoint)."""
    
    pass


class RulesetListResponse(BaseModel):
    """List of all rulesets."""

    items: list[RulesetResponse]


class RulesetActivateResponse(BaseModel):
    """Ruleset activation response."""

    id: int
    version: str
    is_active: bool


class RulesetParamOverrides(BaseModel):
    """Optional parameter overrides for dry-run ruleset simulation."""

    lambda_absent: float | None = Field(default=None, ge=0.0, le=2.0)
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    pathognomonic_floor: float | None = Field(default=None, ge=0.0, le=1.0)
    required_missing_penalty: float | None = Field(default=None, ge=0.0, le=1.0)


class RulesetSimulateRequest(BaseModel):
    """Request payload for running a read-only what-if ruleset simulation."""

    answers: dict[int, AnswerType] = Field(..., min_length=1)
    locale: Literal["en", "km"] = "en"
    param_overrides: RulesetParamOverrides | None = None


class RulesetRankDelta(BaseModel):
    """Comparison of a disease's rank and score between active and simulated rulesets."""

    disease: DiseaseRef
    active_rank: int | None = None
    simulated_rank: int | None = None
    rank_change: int | None = None
    status: Literal["unchanged", "moved_up", "moved_down", "added", "dropped"]
    active_score: float | None = None
    simulated_score: float | None = None
    active_confidence: float | None = None
    simulated_confidence: float | None = None


class RulesetSimulateResponse(BaseModel):
    """Side-by-side comparison of active ruleset vs. simulated ruleset output."""

    active_ruleset_version: str
    simulated_ruleset_version: str
    active_params: dict[str, float]
    simulated_params: dict[str, float]
    active_outcome: DiagnosisOutcome
    simulated_outcome: DiagnosisOutcome
    active_results: list[DiagnosisResultDTO]
    simulated_results: list[DiagnosisResultDTO]
    rank_deltas: list[RulesetRankDelta]
