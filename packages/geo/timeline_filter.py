"""
packages/geo/timeline_filter.py

Dry-Season Optical Filter & Multi-Year Satellite Scene Timeline Builder
======================================================================
In South Asian / tropical environments, monsoon cloud cover (June–September)
and post-monsoon river swelling create significant optical distortion,
specular water reflection, and cloud occlusion.

Defensible satellite verification requires:
1. Dry-season optical filtering (November–May) for maximum ground confidence.
2. Cloud cover gating (default <= 15.0%).
3. Multi-year scene sequencing (T0 baseline, T1..Tk intermediate, Tn post-completion).
4. Full audit transparency: every candidate scene is accounted for, noting
   whether it was retained for audit or excluded (with explicit reason).
"""

import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional, Union

logger = logging.getLogger(__name__)

# Standard Indian dry season: Nov (11) through May (5)
# Monsoon: Jun (6) through Sep (9)
# Post-monsoon transition: Oct (10)
DEFAULT_DRY_SEASON_MONTHS = (11, 12, 1, 2, 3, 4, 5)
DEFAULT_MONSOON_MONTHS = (6, 7, 8, 9)
DEFAULT_MAX_CLOUD_COVER = 15.0


def parse_date(d: Union[str, date, datetime]) -> date:
    """Parses str/date/datetime into standard date."""
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    if isinstance(d, str):
        # Handle ISO strings with Z or offsets
        clean = d.replace("Z", "").split("+")[0].split("T")[0]
        return datetime.strptime(clean, "%Y-%m-%d").date()
    raise ValueError(f"Unsupported date format: {type(d)}")


def is_dry_season(
    date_val: Union[str, date, datetime],
    dry_months: tuple = DEFAULT_DRY_SEASON_MONTHS
) -> bool:
    """
    Returns True if the date falls within the designated dry season months.
    """
    d = parse_date(date_val)
    return d.month in dry_months


def get_season_name(
    date_val: Union[str, date, datetime],
    dry_months: tuple = DEFAULT_DRY_SEASON_MONTHS,
    monsoon_months: tuple = DEFAULT_MONSOON_MONTHS
) -> str:
    """
    Returns 'dry', 'monsoon', or 'transition' based on acquisition date.
    """
    d = parse_date(date_val)
    if d.month in dry_months:
        return "dry"
    if d.month in monsoon_months:
        return "monsoon"
    return "transition"


def compute_scene_quality_score(
    cloud_cover: float,
    is_dry: bool,
    season_name: str
) -> float:
    """
    Computes a normalized quality score [0.0, 1.0] for a satellite scene.
    Factors in cloud clarity and dry-season geometric stability.
    """
    cloud_factor = max(0.0, min(1.0, 1.0 - (float(cloud_cover) / 100.0)))
    if is_dry:
        seasonal_multiplier = 1.0
    elif season_name == "transition":
        seasonal_multiplier = 0.85
    else:  # monsoon
        seasonal_multiplier = 0.55

    score = cloud_factor * seasonal_multiplier
    return round(score, 3)


def filter_and_rank_timeline_scenes(
    scenes: List[Dict[str, Any]],
    dry_season_only: bool = True,
    max_cloud_cover: float = DEFAULT_MAX_CLOUD_COVER,
    min_year: Optional[int] = None,
    max_year: Optional[int] = None
) -> Dict[str, Any]:
    """
    Filters and ranks scenes across a multi-year verification timeline.

    Returns:
        Dict with:
          - total_candidates: count of raw scenes evaluated
          - retained_count: count of scenes meeting optical quality standards
          - excluded_cloud_count: count of scenes dropped due to cloud cover
          - excluded_monsoon_count: count of scenes dropped due to wet season
          - scenes: Chronologically ordered list of scene dicts with audit annotations
          - years_spanned: sorted list of distinct years in retained scenes
    """
    total_candidates = len(scenes)
    excluded_cloud = 0
    excluded_monsoon = 0
    annotated_scenes = []

    for s in scenes:
        scene_copy = dict(s)
        acq_val = scene_copy.get("acquired_at")
        try:
            acq_date = parse_date(acq_val)
            year = acq_date.year
        except Exception:
            acq_date = date.today()
            year = acq_date.year

        cloud = float(scene_copy.get("cloud_cover", 0.0))
        is_dry = is_dry_season(acq_date)
        season = get_season_name(acq_date)
        quality = compute_scene_quality_score(cloud, is_dry, season)

        # Check year boundaries if provided
        year_out_of_bounds = False
        if min_year and year < min_year:
            year_out_of_bounds = True
        if max_year and year > max_year:
            year_out_of_bounds = True

        retained = True
        reasons = []

        if year_out_of_bounds:
            retained = False
            reasons.append(f"Acquisition year {year} outside bounds [{min_year}, {max_year}]")

        if cloud > max_cloud_cover:
            retained = False
            excluded_cloud += 1
            reasons.append(f"Cloud cover {cloud:.1f}% exceeds max threshold {max_cloud_cover:.1f}%")

        if dry_season_only and not is_dry:
            retained = False
            excluded_monsoon += 1
            reasons.append(f"Monsoon/wet season acquisition ({season}) excluded for optical clarity")

        scene_copy["year"] = year
        scene_copy["is_dry_season"] = is_dry
        scene_copy["season_name"] = season
        scene_copy["quality_score"] = quality
        scene_copy["retained_for_audit"] = retained
        scene_copy["exclusion_reason"] = "; ".join(reasons) if reasons else None

        annotated_scenes.append(scene_copy)

    # Sort chronologically
    annotated_scenes.sort(key=lambda x: str(x.get("acquired_at", "")))

    retained_scenes = [s for s in annotated_scenes if s["retained_for_audit"]]
    years_spanned = sorted(list(set(s["year"] for s in retained_scenes)))

    return {
        "total_candidates": total_candidates,
        "retained_count": len(retained_scenes),
        "excluded_cloud_count": excluded_cloud,
        "excluded_monsoon_count": excluded_monsoon,
        "dry_season_only_enforced": dry_season_only,
        "max_cloud_cover_threshold": max_cloud_cover,
        "years_spanned": years_spanned,
        "scenes": annotated_scenes,
        "retained_scenes": retained_scenes
    }


def generate_multi_year_simulated_scenes(
    bbox: List[float],
    work_start: date,
    work_end: date,
    buffer_years: int = 1
) -> List[Dict[str, Any]]:
    """
    Generates deterministic simulated multi-year satellite scenes spanning:
    - Pre-construction baseline year (T0)
    - Construction intermediate years (T1..Tk)
    - Post-construction year (Tn)
    Includes both clear dry-season scenes and cloudy monsoon scenes to enable
    realistic timeline scrubbing and testing.
    """
    scenes = []
    start_year = work_start.year - buffer_years
    end_year = work_end.year + buffer_years

    for yr in range(start_year, end_year + 1):
        # 1. Clear dry-season scene (e.g., February 15)
        dry_dt = datetime(yr, 2, 15, 5, 30, 0)
        phase = "before" if yr < work_start.year else ("during" if yr <= work_end.year else "after")
        scene_id_dry = f"S2_DRY_{yr}0215_T43REQ"
        scenes.append({
            "scene_id": scene_id_dry,
            "provider": "Sentinel-2 (Copernicus)",
            "acquired_at": dry_dt.isoformat() + "Z",
            "cloud_cover": round(2.1 + (yr % 4) * 1.5, 1),
            "bbox": bbox,
            "phase": phase,
            "thumbnail_url": f"https://sentinel-cogs.s3.amazonaws.com/samples/{scene_id_dry}_thumb.jpg",
            "visual_url": f"https://sentinel-cogs.s3.amazonaws.com/samples/{scene_id_dry}_visual.tif",
            "metadata_json": {
                "constellation": "sentinel-2",
                "instrument": "MSI",
                "season": "dry"
            }
        })

        # 2. Cloudy monsoon scene (e.g., July 20)
        wet_dt = datetime(yr, 7, 20, 5, 30, 0)
        scene_id_wet = f"S2_WET_{yr}0720_T43REQ"
        scenes.append({
            "scene_id": scene_id_wet,
            "provider": "Sentinel-2 (Copernicus)",
            "acquired_at": wet_dt.isoformat() + "Z",
            "cloud_cover": round(45.0 + (yr % 3) * 12.0, 1),
            "bbox": bbox,
            "phase": phase,
            "thumbnail_url": f"https://sentinel-cogs.s3.amazonaws.com/samples/{scene_id_wet}_thumb.jpg",
            "visual_url": f"https://sentinel-cogs.s3.amazonaws.com/samples/{scene_id_wet}_visual.tif",
            "metadata_json": {
                "constellation": "sentinel-2",
                "instrument": "MSI",
                "season": "monsoon"
            }
        })

    # Sort by date
    scenes.sort(key=lambda s: s["acquired_at"])
    return scenes
