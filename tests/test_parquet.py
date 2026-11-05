"""Tests for Cloud-Native GeoParquet Lakehouse Module."""

import json
from pathlib import Path

import geopandas as gpd
import pytest
import shapely
from zemin.parquet import (
    geoparquet_to_geojson,
    inspect_geoparquet_metadata,
    read_geoparquet,
    to_geodataframe,
    write_geoparquet,
)


@pytest.fixture
def sample_gdf() -> gpd.GeoDataFrame:
    """Create a sample GeoDataFrame representing seismic monitoring stations."""
    points = [shapely.Point(36.16, 36.20), shapely.Point(36.25, 36.30)]
    return gpd.GeoDataFrame(
        {
            "station_code": ["3123", "3124"],
            "pga_g": [0.654, 0.412],
            "mmi": [8.5, 7.8],
            "geometry": points,
        },
        crs="EPSG:4326",
    )


@pytest.fixture
def sample_geojson() -> dict:
    """Create a sample GeoJSON FeatureCollection."""
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "Antakya Center", "lpi": 18.5, "severity": "Very High"},
                "geometry": {
                    "type": "Point",
                    "coordinates": [36.162, 36.202],
                },
            },
            {
                "type": "Feature",
                "properties": {"name": "Defne", "lpi": 12.0, "severity": "High"},
                "geometry": {
                    "type": "Point",
                    "coordinates": [36.130, 36.170],
                },
            },
        ],
    }


def test_write_and_read_geoparquet_from_gdf(sample_gdf: gpd.GeoDataFrame, tmp_path: Path) -> None:
    parquet_path = tmp_path / "stations.parquet"
    saved_path = write_geoparquet(sample_gdf, parquet_path)
    assert saved_path.exists()
    assert saved_path == parquet_path

    # Read back
    loaded_gdf = read_geoparquet(parquet_path)
    assert len(loaded_gdf) == 2
    assert "pga_g" in loaded_gdf.columns
    assert loaded_gdf.crs is not None
    assert loaded_gdf.crs.to_epsg() == 4326
    assert loaded_gdf["station_code"].tolist() == ["3123", "3124"]


def test_write_and_read_geoparquet_from_geojson_dict(sample_geojson: dict, tmp_path: Path) -> None:
    parquet_path = tmp_path / "liquefaction.parquet"
    write_geoparquet(sample_geojson, parquet_path)
    assert parquet_path.exists()

    loaded_gdf = read_geoparquet(parquet_path)
    assert len(loaded_gdf) == 2
    assert loaded_gdf["lpi"].iloc[0] == 18.5
    assert loaded_gdf.geometry.iloc[0].x == pytest.approx(36.162)
    assert loaded_gdf.geometry.iloc[0].y == pytest.approx(36.202)


def test_geoparquet_to_geojson_conversion(sample_gdf: gpd.GeoDataFrame, tmp_path: Path) -> None:
    parquet_path = tmp_path / "dataset.parquet"
    geojson_path = tmp_path / "dataset.geojson"
    write_geoparquet(sample_gdf, parquet_path)

    geojson_data = geoparquet_to_geojson(parquet_path, geojson_path)
    assert geojson_data["type"] == "FeatureCollection"
    assert len(geojson_data["features"]) == 2
    assert geojson_path.exists()

    with open(geojson_path, encoding="utf-8") as f:
        file_data = json.load(f)
    assert len(file_data["features"]) == 2


def test_inspect_geoparquet_metadata(sample_gdf: gpd.GeoDataFrame, tmp_path: Path) -> None:
    parquet_path = tmp_path / "meta_test.parquet"
    write_geoparquet(sample_gdf, parquet_path)

    meta = inspect_geoparquet_metadata(parquet_path)
    assert meta["file_name"] == "meta_test.parquet"
    assert meta["num_rows"] == 2
    assert meta["num_columns"] == 4
    assert "geometry" in meta["column_names"]
    assert "pga_g" in meta["column_names"]
    assert "geo_metadata" in meta
    # GeoParquet schema has primary_column = 'geometry'
    geo = meta["geo_metadata"]
    assert geo.get("primary_column") == "geometry" or "columns" in geo


def test_to_geodataframe_from_file(sample_geojson: dict, tmp_path: Path) -> None:
    json_path = tmp_path / "source.geojson"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(sample_geojson, f)

    gdf = to_geodataframe(json_path)
    assert len(gdf) == 2
    assert gdf.crs.to_epsg() == 4326


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read_geoparquet(tmp_path / "non_existent.parquet")

    with pytest.raises(FileNotFoundError):
        to_geodataframe(tmp_path / "non_existent.geojson")
