"""
Tests for configuration loader.
"""

import json

import pytest
import yaml

from dao.prog.config.loader import (
    CURRENT_VERSION,
    ConfigurationLoader,
    config_cache,
    file_stamp,
    read_configuration,
    write_configuration,
)


@pytest.fixture
def temp_config_dir(tmp_path):
    """Create temporary config directory."""
    return tmp_path


@pytest.fixture
def sample_unversioned_config(prices):
    """Sample unversioned configuration."""
    return {
        "prices": prices,
        "database ha": {
            "engine": "sqlite",
            "database": "test.db"
        },
        "logging level": "info",
        "custom_field": "should_be_preserved",
        "meteoserver-key": "test_api_key"
    }


@pytest.fixture
def sample_secrets():
    """Sample secrets."""
    return {
        "db_password": "secret123",
        "api_key": "key456"
    }


class TestConfigurationLoader:
    """Test configuration loader functionality."""
    
    def test_load_nonexistent_config(self, temp_config_dir):
        """Test error when config file doesn't exist."""
        config_path = temp_config_dir / "nonexistent.json"
        loader = ConfigurationLoader(config_path)
        
        with pytest.raises(FileNotFoundError):
            loader.load_and_validate()
    
    def test_load_secrets(self, temp_config_dir, sample_secrets):
        """Test loading secrets via property."""
        config_path = temp_config_dir / "options.yaml"
        secrets_path = temp_config_dir / "secrets.yaml"
        
        config_path.write_text(json.dumps({}))
        secrets_path.write_text(json.dumps(sample_secrets))
        
        loader = ConfigurationLoader(config_path, secrets_path)
        secrets = loader.secrets
        
        assert secrets == sample_secrets
    
    def test_load_secrets_file_missing(self, temp_config_dir):
        """Test loading when secrets file doesn't exist."""
        config_path = temp_config_dir / "options.yaml"
        secrets_path = temp_config_dir / "nonexistent_secrets.yaml"
        
        config_path.write_text(json.dumps({}))
        
        loader = ConfigurationLoader(config_path, secrets_path)
        secrets = loader.secrets
        
        assert secrets == {}
    
    def test_migrate_unversioned_to_v0(self, temp_config_dir, sample_unversioned_config):
        """Test migration from unversioned to current version."""
        config_path = temp_config_dir / "options.json"
        config_path.write_text(json.dumps(sample_unversioned_config))

        loader = ConfigurationLoader(config_path)
        loader.load_and_validate()

        # Config file should have been updated with a version field
        with loader.config_path.open(encoding="utf-8") as f:
            migrated = read_configuration(f, loader.config_path)
        assert migrated["config_version"] == CURRENT_VERSION

    def test_backup_creation(self, temp_config_dir, sample_unversioned_config):
        """Test backup creation before migration."""
        config_path = temp_config_dir / "options.json"
        backup_path = temp_config_dir / "options_unversioned.json"

        config_path.write_text(json.dumps(sample_unversioned_config))

        loader = ConfigurationLoader(config_path)
        loader.load_and_validate()

        # Backup should exist with the pre-migration version name
        assert backup_path.exists()

        # Backup should contain original data
        backup_data = json.loads(backup_path.read_text())
        assert backup_data == sample_unversioned_config

    def test_save_preserves_unknown_keys(self, temp_config_dir, prices):
        """Test that saving preserves unknown keys."""
        config_path = temp_config_dir / "options2.yaml"

        original_data = {
            "prices": prices,
            "meteoserver_key": "test_api_key",
            "unknown_field": "should_be_kept",
            "config_version": CURRENT_VERSION,
        }

        with config_path.open("w", encoding="utf-8") as f:
            write_configuration(original_data, f, config_path)

        loader = ConfigurationLoader(config_path)
        loader.load_and_validate()

        # Save with only known fields
        new_data = {
            "meteoserver_key": "updated_api_key",
            "config_version": CURRENT_VERSION,
        }

        loader.save(new_data)

        # Read back and check
        with loader.config_path.open(encoding="utf-8") as f:
            saved_data = read_configuration(f, loader.config_path)

        assert saved_data.get("meteoserver_key") == "updated_api_key" or saved_data.get("weather", {}).get("meteoserver_key") == "updated_api_key"
        assert saved_data["unknown_field"] == "should_be_kept"
        assert saved_data["config_version"] == CURRENT_VERSION


class TestConfigCache:
    """Test the process-wide configuration cache."""

    @pytest.fixture(autouse=True)
    def clean_cache(self):
        """Every test starts and ends with an empty cache."""
        config_cache.invalidate()
        yield
        config_cache.invalidate()

    @staticmethod
    def write_config(config_path, log_level, prices):
        data = {
            "config_version": CURRENT_VERSION,
            "prices": prices,
            "dao": {"log_level": log_level},
        }
        with config_path.open("w", encoding="utf-8") as f:
            write_configuration(data, f, config_path)

    def test_cached_config_is_reused(self, temp_config_dir, prices):
        """An unchanged config file is loaded only once."""
        config_path = temp_config_dir / "options.yaml"
        self.write_config(config_path, "info", prices)

        config1, loader1 = config_cache.get(config_path)
        config2, loader2 = config_cache.get(config_path)

        assert config1 is config2
        assert loader1 is loader2

    def test_changed_config_is_reloaded(self, temp_config_dir, prices):
        """A changed config file is read again, also within one process."""
        config_path = temp_config_dir / "options.yaml"
        self.write_config(config_path, "info", prices)

        config1, _ = config_cache.get(config_path)
        assert config1.dao.log_level == "info"

        self.write_config(config_path, "debug", prices)

        config2, _ = config_cache.get(config_path)
        assert config2 is not config1
        assert config2.dao.log_level == "debug"

    def test_changed_secrets_are_reloaded(self, temp_config_dir, prices):
        """A changed secrets file invalidates the cached config as well."""
        config_path = temp_config_dir / "options.yaml"
        secrets_path = temp_config_dir / "secrets.yaml"
        self.write_config(config_path, "info", prices)
        secrets_path.write_text("api_key: key456\n")

        config1, loader1 = config_cache.get(config_path)
        assert loader1.secrets == {"api_key": "key456"}

        secrets_path.write_text("api_key: new_key\n")

        config2, loader2 = config_cache.get(config_path)
        assert config2 is not config1
        assert loader2.secrets == {"api_key": "new_key"}

    def test_invalidate_forces_reload(self, temp_config_dir, prices):
        """After invalidate() the config is read from disk again."""
        config_path = temp_config_dir / "options.yaml"
        self.write_config(config_path, "info", prices)

        config1, _ = config_cache.get(config_path)
        config_cache.invalidate()
        config2, _ = config_cache.get(config_path)

        assert config2 is not config1
        assert config2.dao.log_level == config1.dao.log_level

    def test_legacy_json_path_reaches_migrated_yaml(self, temp_config_dir, prices):
        """A path to options.json is served from options.yaml once that exists."""
        yaml_path = temp_config_dir / "options.yaml"
        self.write_config(yaml_path, "debug", prices)

        config, loader = config_cache.get(temp_config_dir / "options.json")

        assert loader.config_path == yaml_path
        assert config.dao.log_level == "debug"
        # the same file through its own name comes from the cache
        assert config_cache.get(yaml_path)[0] is config

    def test_failed_load_does_not_keep_other_config_cached(self, temp_config_dir, prices):
        """A failing load never leaves the configuration of another file cached."""
        config_path = temp_config_dir / "options.yaml"
        broken_path = temp_config_dir / "broken_options.yaml"
        self.write_config(config_path, "info", prices)
        broken_path.write_text("config_version: 3\nprices: [unclosed\n")

        config1, _ = config_cache.get(config_path)

        with pytest.raises(yaml.YAMLError):
            config_cache.get(broken_path)

        # the first file is read again, not served from the cache
        config2, _ = config_cache.get(config_path)
        assert config2 is not config1
        assert config2.dao.log_level == "info"

    def test_file_stamp_of_missing_file(self, temp_config_dir):
        """A missing file has no stamp."""
        assert file_stamp(temp_config_dir / "nonexistent.yaml") is None
