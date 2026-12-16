"""Pydantic request models for the Web Studio API."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel


class SSHConnectRequest(BaseModel):
    host: str = ""
    port: int = 22
    username: str = ""
    password: Optional[str] = None
    passphrase: Optional[str] = None
    key_path: Optional[str] = None
    key_data: Optional[str] = None
    remote_repo_path: str = ""
    remote_base_path: str = ""
    member_name: str = ""
    profile_name: str = ""
    auto_create_workspace: bool = True
    auto_connect: bool = True
    save_password: bool = True
    slurm_defaults: Optional[dict[str, Any]] = None


class SSHSetupKeyRequest(BaseModel):
    member_name: str = ""


class SSHSwitchWorkspaceRequest(BaseModel):
    member_name: str = ""
    auto_create: bool = True


class JobSubmitRequest(BaseModel):
    case_name: str


class JobCancelRequest(BaseModel):
    job_id: str


class CaseDownloadRequest(BaseModel):
    case_name: str
    overwrite: bool = False


class DomainBoxRequest(BaseModel):
    config: dict[str, Any]
    bounds: Optional[dict[str, list[float]]] = None


class GenerateCaseRequest(BaseModel):
    config: dict[str, Any]
    upload_to_cluster: bool = False
    generate_remotely: bool = False
    submit_slurm: bool = False
    # Default to a pure validation request so a caller that forgets to set an
    # explicit action can never be surprised by filesystem mutation.
    generate_locally: bool = False


class RefinementStudyRequest(BaseModel):
    config: dict[str, Any]
    levels: list[int] = [20, 30, 45]
    co_refine_surface: bool = False
    generate_locally: bool = True
    upload_to_cluster: bool = False
    submit_slurm: bool = False


__all__ = [
    "SSHConnectRequest",
    "SSHSetupKeyRequest",
    "SSHSwitchWorkspaceRequest",
    "JobSubmitRequest",
    "JobCancelRequest",
    "CaseDownloadRequest",
    "DomainBoxRequest",
    "GenerateCaseRequest",
    "RefinementStudyRequest",
]
