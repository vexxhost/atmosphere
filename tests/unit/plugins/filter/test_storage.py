# Copyright (c) 2026 VEXXHOST, Inc.
# SPDX-License-Identifier: Apache-2.0

import pytest
from ansible.errors import AnsibleFilterError
from ansible_collections.vexxhost.atmosphere.plugins.filter.storage import (
    FilterModule,
    StorageConfig,
    storage_to_ceph_provisioners_helm_values,
    storage_to_cinder_helm_values,
    storage_to_glance_helm_values,
    storage_to_libvirt_helm_values,
    storage_to_nova_helm_values,
    storage_to_service_image_disk_format,
    storage_uses_ceph,
)
from pydantic import ValidationError

DEFAULT_STORAGE = {
    "images": {
        "default": "rbd1",
        "backends": {
            "rbd1": {
                "type": "rbd",
                "pool": "glance.images",
                "replication": 3,
                "crush_rule": "replicated_rule",
                "chunk_size": 8,
                "user": "glance",
            }
        },
    },
    "volumes": {
        "default": "rbd1",
        "backends": {
            "rbd1": {
                "type": "rbd",
                "pool": "cinder.volumes",
                "replication": 3,
                "crush_rule": "replicated_rule",
                "user": "cinder",
                "secret_uuid": "457eb676-33da-42ec-9a8c-9293d545c337",
            }
        },
    },
    "backup": {
        "type": "rbd",
        "pool": "cinder.backups",
        "replication": 3,
        "crush_rule": "replicated_rule",
        "user": "cinderbackup",
    },
    "ephemeral": {
        "type": "rbd",
        "pool": "vms",
        "replication": 3,
        "crush_rule": "replicated_rule",
        "user": "cinder",
        "secret_uuid": "457eb676-33da-42ec-9a8c-9293d545c337",
    },
}

_EC_BACKEND = {
    "type": "rbd-ec",
    "pool": "cinder.volumes.ec",
    "erasure_coded": {
        "k": 4,
        "m": 2,
        "failure_domain": "host",
    },
    "metadata_replication": 3,
    "user": "cinder-ec",
    "secret_uuid": "808c5658-7c46-4818-8f26-82a217e3a57a",
}

_POWERSTORE_BACKEND = {
    "type": "powerstore",
    "address": "10.0.0.1",
    "username": "admin",
    "password": "secret",
    "protocol": "iscsi",
}

_NETAPP_ISCSI_BACKEND = {
    "type": "netapp",
    "protocol": "iscsi",
    "address": "10.0.0.10",
    "username": "admin",
    "password": "secret",
    "vserver": "svm_cinder",
}

_PURE_ISCSI_BACKEND = {
    "type": "pure",
    "protocol": "iscsi",
    "address": "10.0.0.2",
    "api_token": "token123",
}

_STORPOOL_BACKEND = {
    "type": "storpool",
    "template": "hybrid-2ssd",
}

_NIMBLE_ISCSI_BACKEND = {
    "type": "nimble",
    "protocol": "iscsi",
    "address": "10.0.0.3",
    "username": "admin",
    "password": "secret",
}

_NIMBLE_FC_BACKEND = {
    "type": "nimble",
    "protocol": "fc",
    "address": "10.0.0.3",
    "username": "admin",
    "password": "secret",
}

_NIMBLE_POD_SECURITY_CONTEXT = {
    "cinder_volume": {
        "container": {
            "cinder_volume": {
                "privileged": True,
            }
        }
    }
}


class TestValidation:
    def test_empty_storage_is_valid(self):
        cfg = StorageConfig.model_validate({})
        assert cfg.images is None
        assert cfg.volumes is None
        assert cfg.backup is None
        assert cfg.ephemeral is None

    def test_extra_fields_rejected(self):
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            StorageConfig.model_validate({"unknown_field": "value"})

    def test_extra_field_in_volume_backend_rejected(self):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "rbd1",
                        "backends": {
                            "rbd1": {
                                **DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                                "extra": True,
                            }
                        },
                    }
                }
            )

    def test_backup_none_drops_rbd_keys_from_recursive_combine(self):
        """Mimic Ansible's ``combine(recursive=True)`` of role defaults
        with a non-Ceph user override that flips ``backup.type`` to
        ``none``. The rbd keys leaked from defaults must not cause
        validation to fail.
        """
        cfg = StorageConfig.model_validate(
            {
                **DEFAULT_STORAGE,
                "backup": {
                    **DEFAULT_STORAGE["backup"],
                    "type": "none",
                },
            }
        )
        assert cfg.backup is not None
        assert cfg.backup.type == "none"

    def test_ephemeral_local_drops_rbd_keys_from_recursive_combine(self):
        cfg = StorageConfig.model_validate(
            {
                **DEFAULT_STORAGE,
                "ephemeral": {
                    **DEFAULT_STORAGE["ephemeral"],
                    "type": "local",
                },
            }
        )
        assert cfg.ephemeral is not None
        assert cfg.ephemeral.type == "local"

    def test_typo_in_backup_none_still_rejected(self):
        """Pruning only drops keys that belong to *another* variant of
        the same union. Genuine typos within the chosen variant must
        still trigger ``extra="forbid"``.
        """
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            StorageConfig.model_validate({"backup": {"type": "none", "typo": "value"}})

    def test_erasure_coded_m_gt_k_rejected(self):
        with pytest.raises(ValidationError, match="m.*must not exceed k"):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "ec1",
                        "backends": {
                            "ec1": {
                                "type": "rbd-ec",
                                "pool": "test",
                                "erasure_coded": {
                                    "k": 2,
                                    "m": 3,
                                    "failure_domain": "host",
                                },
                                "metadata_replication": 3,
                                "user": "cinder",
                                "secret_uuid": "457eb676-33da-42ec-9a8c-9293d545c337",
                            }
                        },
                    }
                }
            )

    def test_erasure_coded_m_equal_k_valid(self):
        cfg = StorageConfig.model_validate(
            {
                "volumes": {
                    "default": "ec1",
                    "backends": {
                        "ec1": {
                            "type": "rbd-ec",
                            "pool": "test",
                            "erasure_coded": {
                                "k": 3,
                                "m": 3,
                                "failure_domain": "host",
                            },
                            "metadata_replication": 3,
                            "user": "cinder",
                            "secret_uuid": "457eb676-33da-42ec-9a8c-9293d545c337",
                        }
                    },
                }
            }
        )

        assert cfg.volumes is not None
        backend = cfg.volumes.backends["ec1"]
        assert getattr(backend, "erasure_coded").m == 3

    def test_image_default_not_in_backends(self):
        with pytest.raises(ValidationError, match="default.*not in backends"):
            StorageConfig.model_validate(
                {
                    "images": {
                        "default": "missing",
                        "backends": {
                            "rbd1": {
                                "type": "rbd",
                                "pool": "glance.images",
                                "user": "glance",
                            },
                        },
                    }
                }
            )

    def test_volume_default_not_in_backends(self):
        with pytest.raises(ValidationError, match="default.*not in backends"):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "missing",
                        "backends": {
                            "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                        },
                    }
                }
            )

    def test_empty_backends_rejected(self):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "rbd1",
                        "backends": {},
                    }
                }
            )

    def test_volume_backend_set_to_none_is_dropped(self):
        cfg = StorageConfig.model_validate(
            {
                "volumes": {
                    "default": "ceph",
                    "backends": {
                        "rbd1": None,
                        "ceph": {
                            "type": "rbd",
                            "pool": "vms",
                            "user": "cinder",
                            "secret_uuid": "af49f2ad-75fc-4a0c-8ec0-f6e35bac5413",
                        },
                    },
                },
            }
        )

        assert cfg.volumes is not None
        assert set(cfg.volumes.backends) == {"ceph"}

    def test_image_backend_set_to_none_is_dropped(self):
        cfg = StorageConfig.model_validate(
            {
                "images": {
                    "default": "cinder_store",
                    "backends": {
                        "rbd1": None,
                        "cinder_store": {"type": "cinder"},
                    },
                },
            }
        )

        assert cfg.images is not None
        assert set(cfg.images.backends) == {"cinder_store"}

    def test_invalid_backend_type_rejected(self):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "bad",
                        "backends": {
                            "bad": {"type": "nonexistent"},
                        },
                    }
                }
            )

    def test_invalid_secret_uuid_rejected(self):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "rbd1",
                        "backends": {
                            "rbd1": {
                                **DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                                "secret_uuid": "not-a-uuid",
                            }
                        },
                    }
                }
            )

    def test_netapp_rejects_nvme(self):
        with pytest.raises(ValidationError) as exc:
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "netapp",
                        "backends": {
                            "netapp": {**_NETAPP_ISCSI_BACKEND, "protocol": "nvme"}
                        },
                    }
                }
            )
        (error,) = exc.value.errors()
        assert error["loc"][-1] == "protocol"
        assert error["type"] == "literal_error"

    @pytest.mark.parametrize("shares", [None, "", "   \n  ", [], [""]])
    def test_netapp_nfs_requires_shares_config(self, shares):
        backend = {**_NETAPP_ISCSI_BACKEND, "protocol": "nfs"}
        if shares is not None:
            backend["nfs_shares_config"] = shares
        with pytest.raises(ValidationError, match="NetApp NFS backends require"):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "netapp",
                        "backends": {"netapp": backend},
                    },
                }
            )

    @pytest.mark.parametrize("protocol", ["iscsi", "fc"])
    def test_netapp_non_nfs_rejects_shares_config(self, protocol):
        with pytest.raises(ValidationError, match="only valid for NetApp NFS backends"):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "netapp",
                        "backends": {
                            "netapp": {
                                **_NETAPP_ISCSI_BACKEND,
                                "protocol": protocol,
                                "nfs_shares_config": ["10.0.0.20:/cinder"],
                            },
                        },
                    },
                }
            )

    @pytest.mark.parametrize("port", [-1, 0, 65536, True, False])
    def test_netapp_rejects_invalid_server_port(self, port):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "netapp",
                        "backends": {
                            "netapp": {**_NETAPP_ISCSI_BACKEND, "server_port": port},
                        },
                    },
                }
            )

    @pytest.mark.parametrize(
        "option",
        [
            "volume_backend_name",
            "volume_driver",
            "netapp_storage_family",
            "netapp_storage_protocol",
            "netapp_server_hostname",
            "netapp_server_port",
            "NETAPP_SERVER_PORT",
            "netapp_login",
            "netapp_password",
            "NetApp_Password",
            "netapp_vserver",
            "netapp_transport_type",
            "use_multipath_for_image_xfer",
            "nfs_shares_config",
            "nfs_shares_config_content",
            "NFS_SHARES_CONFIG_CONTENT",
        ],
    )
    def test_netapp_options_cannot_override_managed_fields(self, option):
        with pytest.raises(ValidationError, match="cannot override managed options"):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "netapp",
                        "backends": {
                            "netapp": {
                                **_NETAPP_ISCSI_BACKEND,
                                "netapp_options": {option: "override"},
                            },
                        },
                    },
                }
            )

    @pytest.mark.parametrize(
        "netapp_options",
        [
            {"netapp_lun_ostype": None},
            {"netapp_lun_ostype": {"nested": "dict"}},
            {"netapp_lun_ostype": [["nested"]]},
            {"netapp_lun_ostype": "line1\nline2"},
            {"netapp_lun_ostype": ["ok", "bad\nline"]},
            {"bad=key": "value"},
            {"": "value"},
            {"netapp_password ": "hijacked"},
            {" netapp_password": "hijacked"},
            {"#comment": "value"},
            {";comment": "value"},
            {"netapp_lun_ostype": "linux", "NETAPP_LUN_OSTYPE": "windows"},
            {"netapp_max_over_subscription_ratio": float("nan")},
            {"netapp_max_over_subscription_ratio": float("inf")},
        ],
    )
    def test_netapp_options_rejects_non_ini_safe_entries(self, netapp_options):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "netapp",
                        "backends": {
                            "netapp": {
                                **_NETAPP_ISCSI_BACKEND,
                                "netapp_options": netapp_options,
                            },
                        },
                    },
                }
            )

    def test_erasure_coded_k_below_minimum_rejected(self):
        with pytest.raises(ValidationError):
            StorageConfig.model_validate(
                {
                    "volumes": {
                        "default": "ec1",
                        "backends": {
                            "ec1": {
                                "type": "rbd-ec",
                                "pool": "test",
                                "erasure_coded": {
                                    "k": 1,
                                    "m": 1,
                                    "failure_domain": "host",
                                },
                                "metadata_replication": 3,
                                "user": "cinder",
                                "secret_uuid": "457eb676-33da-42ec-9a8c-9293d545c337",
                            }
                        },
                    }
                }
            )

    def test_defaults_applied(self):
        """Verify optional fields use their defaults when omitted."""
        cfg = StorageConfig.model_validate(
            {
                "volumes": {
                    "default": "rbd1",
                    "backends": {
                        "rbd1": {
                            "type": "rbd",
                            "pool": "test",
                            "user": "cinder",
                            "secret_uuid": "457eb676-33da-42ec-9a8c-9293d545c337",
                        }
                    },
                }
            }
        )
        backend = cfg.volumes.backends["rbd1"]
        assert backend.replication == 3
        assert backend.crush_rule == "replicated_rule"
        assert backend.chunk_size == 8


class TestStorageToCinderHelmValues:
    @pytest.mark.parametrize(
        "backend",
        [
            _POWERSTORE_BACKEND,
            _PURE_ISCSI_BACKEND,
            _NIMBLE_ISCSI_BACKEND,
            _STORPOOL_BACKEND,
        ],
    )
    def test_backend_masks_survive_repeated_rendering(self, backend):
        storage = {
            "volumes": {
                "default": "external",
                "backends": {"rbd1": None, "unused": None, "external": backend},
            },
            "backup": {"type": "none"},
        }
        for _ in range(2):
            result = storage_to_cinder_helm_values(storage)
            assert result["conf"]["backends"]["rbd1"] is None
            assert "unused" not in result["conf"]["backends"]
            assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "external"
        assert storage["volumes"]["backends"]["rbd1"] is None
        assert storage["volumes"]["backends"]["unused"] is None

    def test_default_rbd(self):
        result = storage_to_cinder_helm_values(DEFAULT_STORAGE)
        assert result["storage"] == "ceph"
        assert "rbd1" in result["conf"]["backends"]
        backend = result["conf"]["backends"]["rbd1"]
        assert backend["volume_driver"] == "cinder.volume.drivers.rbd.RBDDriver"
        assert backend["rbd_pool"] == "cinder.volumes"
        assert backend["rbd_user"] == "cinder"
        assert backend["rbd_secret_uuid"] == "457eb676-33da-42ec-9a8c-9293d545c337"
        assert backend["rbd_ceph_conf"] == "/etc/ceph/ceph.conf"
        assert backend["rbd_flatten_volume_from_snapshot"] is False
        assert backend["report_discard_supported"] is True
        assert backend["rbd_max_clone_depth"] == 5
        assert backend["rbd_store_chunk_size"] == 8
        assert backend["rados_connect_timeout"] == -1
        assert backend["image_volume_cache_enabled"] is True
        assert backend["image_volume_cache_max_size_gb"] == 200
        assert backend["image_volume_cache_max_count"] == 50
        assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "rbd1"
        assert result["conf"]["cinder"]["DEFAULT"]["default_volume_type"] == "rbd1"
        assert result["ceph_client"]["internal_ceph_backend"] == "rbd1"

    def test_renamed_default_rbd_masks_rbd1(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ceph",
                "backends": {
                    "rbd1": None,
                    "ceph": {
                        "type": "rbd",
                        "pool": "vms",
                        "user": "cinder",
                        "secret_uuid": "af49f2ad-75fc-4a0c-8ec0-f6e35bac5413",
                    },
                    "ecpool": {
                        "type": "rbd-ec",
                        "pool": "ecpool_metadata",
                        "data_pool": "ecpool",
                        "user": "ec-pool",
                        "secret_uuid": "0a5880da-fae4-469e-9d3c-b64c12030c9d",
                        "metadata_replication": 3,
                        "erasure_coded": {
                            "k": 2,
                            "m": 2,
                            "failure_domain": "host",
                        },
                    },
                },
            },
        }

        result = storage_to_cinder_helm_values(storage)

        assert set(result["conf"]["backends"]) == {"rbd1", "ceph", "ecpool"}
        assert result["conf"]["backends"]["rbd1"] is None
        assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "ceph,ecpool"
        assert result["conf"]["cinder"]["DEFAULT"]["default_volume_type"] == "ceph"
        assert result["ceph_client"]["internal_ceph_backend"] == "ceph"

    def test_rbd_custom_chunk_size(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": {
                        **DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                        "chunk_size": 16,
                    }
                },
            },
        }
        result = storage_to_cinder_helm_values(storage)
        assert result["conf"]["backends"]["rbd1"]["rbd_store_chunk_size"] == 16
        assert result["conf"]["ceph"]["pools"]["cinder.volumes"]["chunk_size"] == 16

    def test_multiple_rbd_backends(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "rbd2": {
                        "type": "rbd",
                        "pool": "cinder.volumes.ssd",
                        "replication": 2,
                        "crush_rule": "ssd_rule",
                        "user": "cinder-ssd",
                        "secret_uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                    },
                },
            },
        }
        result = storage_to_cinder_helm_values(storage)
        assert "rbd1" in result["conf"]["backends"]
        assert "rbd2" in result["conf"]["backends"]
        assert result["conf"]["backends"]["rbd2"]["rbd_pool"] == "cinder.volumes.ssd"
        assert result["conf"]["backends"]["rbd2"]["rbd_user"] == "cinder-ssd"
        pools = result["conf"]["ceph"]["pools"]
        assert "cinder.volumes" in pools
        assert "cinder.volumes.ssd" in pools
        assert pools["cinder.volumes.ssd"]["replication"] == 2
        assert pools["cinder.volumes.ssd"]["crush_rule"] == "ssd_rule"
        assert "rbd1,rbd2" == result["conf"]["cinder"]["DEFAULT"]["enabled_backends"]

    def test_ceph_backup_config(self):
        result = storage_to_cinder_helm_values(DEFAULT_STORAGE)
        cinder_default = result["conf"]["cinder"]["DEFAULT"]
        assert (
            cinder_default["backup_driver"]
            == "cinder.backup.drivers.ceph.CephBackupDriver"
        )
        assert cinder_default["backup_ceph_conf"] == "/etc/ceph/ceph.conf"
        assert cinder_default["backup_ceph_user"] == "cinderbackup"
        assert cinder_default["backup_ceph_pool"] == "cinder.backups"

    def test_ceph_pools_generated(self):
        result = storage_to_cinder_helm_values(DEFAULT_STORAGE)
        pools = result["conf"]["ceph"]["pools"]
        assert "cinder.volumes" in pools
        assert pools["cinder.volumes"]["replication"] == 3
        assert pools["cinder.volumes"]["crush_rule"] == "replicated_rule"
        assert pools["cinder.volumes"]["chunk_size"] == 8
        assert pools["cinder.volumes"]["app_name"] == "cinder-volume"
        assert "backup" in pools
        assert pools["backup"]["app_name"] == "cinder-backup"

    def test_ec_pool_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "rbd_ec": _EC_BACKEND,
                },
            },
        }
        result = storage_to_cinder_helm_values(storage)

        assert "rbd_ec" in result["conf"]["backends"]
        ec_backend = result["conf"]["backends"]["rbd_ec"]
        assert ec_backend["rbd_pool"] == "cinder.volumes.ec"
        assert ec_backend["rbd_data_pool"] == "cinder.volumes.ec.data"
        assert ec_backend["rbd_user"] == "cinder-ec"
        assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "rbd1,rbd_ec"

        pools = result["conf"]["ceph"]["pools"]
        assert "cinder.volumes.ec" in pools
        ec_pool = pools["cinder.volumes.ec"]
        assert ec_pool["erasure_coded"]["k"] == 4
        assert ec_pool["erasure_coded"]["m"] == 2
        assert ec_pool["erasure_coded"]["failure_domain"] == "host"
        assert ec_pool["metadata"]["replication"] == 3
        assert ec_pool["metadata"]["crush_rule"] == "replicated_rule"
        assert ec_pool["app_name"] == "cinder-volume"

    def test_ec_with_device_class(self):
        ec_backend = {
            **_EC_BACKEND,
            "erasure_coded": {**_EC_BACKEND["erasure_coded"], "device_class": "ssd"},
        }
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ec1",
                "backends": {"ec1": ec_backend},
            },
        }
        result = storage_to_cinder_helm_values(storage)
        pool = result["conf"]["ceph"]["pools"]["cinder.volumes.ec"]
        assert pool["erasure_coded"]["device_class"] == "ssd"

    def test_ec_with_custom_data_pool(self):
        ec_backend = {**_EC_BACKEND, "data_pool": "custom-data-pool"}
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ec1",
                "backends": {"ec1": ec_backend},
            },
        }
        result = storage_to_cinder_helm_values(storage)
        assert result["conf"]["backends"]["ec1"]["rbd_data_pool"] == "custom-data-pool"
        pool = result["conf"]["ceph"]["pools"]["cinder.volumes.ec"]
        assert pool["erasure_coded"]["data_pool_name"] == "custom-data-pool"

    def test_ec_with_custom_metadata_crush_rule(self):
        ec_backend = {**_EC_BACKEND, "crush_rule": "ssd_rule"}
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ec1",
                "backends": {"ec1": ec_backend},
            },
        }
        result = storage_to_cinder_helm_values(storage)
        pool = result["conf"]["ceph"]["pools"]["cinder.volumes.ec"]
        assert pool["metadata"]["crush_rule"] == "ssd_rule"

    def test_powerstore_backend_iscsi(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ps",
                "backends": {"ps": _POWERSTORE_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["ps"]
        assert "PowerStoreDriver" in backend["volume_driver"]
        assert backend["san_ip"] == "10.0.0.1"
        assert backend["san_login"] == "admin"
        assert backend["san_password"] == "secret"
        assert backend["storage_protocol"] == "iSCSI"
        assert backend["use_multipath_for_image_xfer"] is True
        assert result["conf"]["enable_iscsi"] is True
        assert result["manifests"]["job_storage_init"] is False

    def test_powerstore_backend_fc(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ps",
                "backends": {
                    "ps": {**_POWERSTORE_BACKEND, "protocol": "fc"},
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        assert result["conf"]["backends"]["ps"]["storage_protocol"] == "FC"

    def test_netapp_iscsi_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "netapp",
                "backends": {"netapp": _NETAPP_ISCSI_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["netapp"]
        assert (
            backend["volume_driver"]
            == "cinder.volume.drivers.netapp.common.NetAppDriver"
        )
        assert backend["netapp_storage_family"] == "ontap_cluster"
        assert backend["netapp_storage_protocol"] == "iscsi"
        assert backend["netapp_server_hostname"] == "10.0.0.10"
        assert "netapp_server_port" not in backend
        assert backend["netapp_login"] == "admin"
        assert backend["netapp_password"] == "secret"
        assert backend["netapp_vserver"] == "svm_cinder"
        assert backend["netapp_transport_type"] == "https"
        assert backend["use_multipath_for_image_xfer"] is True
        assert result["conf"]["enable_iscsi"] is True
        assert result["pod"]["useHostNetwork"] == {"volume": True}
        assert "security_context" not in result["pod"]
        assert result["manifests"]["job_storage_init"] is False

    def test_netapp_fc_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "netapp",
                "backends": {
                    "netapp": {
                        **_NETAPP_ISCSI_BACKEND,
                        "protocol": "fc",
                        "transport_type": "http",
                    },
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["netapp"]
        assert backend["netapp_storage_protocol"] == "fc"
        assert backend["netapp_transport_type"] == "http"
        assert "netapp_server_port" not in backend
        assert backend["use_multipath_for_image_xfer"] is True

    @pytest.mark.parametrize(
        ("shares_input", "expected_shares"),
        [
            (["10.0.0.20:/cinder"], ["10.0.0.20:/cinder"]),
            ("10.0.0.20:/cinder", ["10.0.0.20:/cinder"]),
            (
                " 10.0.0.20:/cinder \n\n [fd00::2]:/cinder2 \n",
                ["10.0.0.20:/cinder", "[fd00::2]:/cinder2"],
            ),
        ],
    )
    def test_netapp_nfs_backend_with_shares_config(self, shares_input, expected_shares):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "netapp",
                "backends": {
                    "netapp": {
                        **_NETAPP_ISCSI_BACKEND,
                        "protocol": "nfs",
                        "nfs_shares_config": shares_input,
                    },
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["netapp"]
        assert backend["netapp_storage_protocol"] == "nfs"
        assert backend["nfs_shares_config"] == expected_shares

    def test_netapp_backend_custom_options(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "netapp",
                "backends": {
                    "netapp": {
                        **_NETAPP_ISCSI_BACKEND,
                        "transport_type": "http",
                        "server_port": 8080,
                        "use_multipath_for_image_xfer": False,
                        "netapp_options": {
                            "netapp_lun_space_reservation": "disabled",
                            "netapp_lun_ostype": "linux",
                            "netapp_api_trace_pattern": ".*",
                            "netapp_max_over_subscription_ratio": 2.5,
                            "netapp_copyoffload_tool_path": ["a", "b"],
                            "netapp_disaggregated_platform": True,
                            "netapp_lun_timeout": 30,
                        },
                    },
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["netapp"]
        assert backend["netapp_storage_protocol"] == "iscsi"
        assert backend["netapp_transport_type"] == "http"
        assert backend["netapp_server_port"] == 8080
        assert backend["use_multipath_for_image_xfer"] is False
        assert backend["netapp_lun_space_reservation"] == "disabled"
        assert backend["netapp_lun_ostype"] == "linux"
        assert backend["netapp_api_trace_pattern"] == ".*"
        assert backend["netapp_max_over_subscription_ratio"] == 2.5
        assert backend["netapp_copyoffload_tool_path"] == ["a", "b"]
        assert backend["netapp_disaggregated_platform"] is True
        assert backend["netapp_lun_timeout"] == 30

    @pytest.mark.parametrize("order", [("pure", "netapp"), ("netapp", "pure")])
    def test_netapp_preserves_pure_pod_settings(self, order):
        backends = {"netapp": _NETAPP_ISCSI_BACKEND, "pure": _PURE_ISCSI_BACKEND}
        storage = {
            "volumes": {
                "default": "netapp",
                "backends": {name: backends[name] for name in order},
            }
        }
        pod = storage_to_cinder_helm_values(storage)["pod"]

        assert pod["useHostNetwork"] == {"volume": True, "backup": True}
        context = pod["security_context"]
        assert context["cinder_volume"]["container"]["cinder_volume"] == {
            "privileged": True,
            "readOnlyRootFilesystem": True,
        }
        assert context["cinder_backup"]["container"]["cinder_backup"]["privileged"]

    def test_netapp_with_rbd1_default_nulled_out(self):
        storage = {
            "images": {
                "default": "cinder_store",
                "backends": {
                    "rbd1": None,
                    "cinder_store": {"type": "cinder"},
                },
            },
            "volumes": {
                "default": "netapp1",
                "backends": {
                    "rbd1": None,
                    "netapp1": _NETAPP_ISCSI_BACKEND,
                },
            },
            "backup": {"type": "none"},
            "ephemeral": {"type": "local"},
        }
        result = storage_to_cinder_helm_values(storage)

        assert not result["conf"]["backends"].get("rbd1")
        assert result["storage"] == "netapp"
        assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "netapp1"
        assert result["conf"]["cinder"]["DEFAULT"]["default_volume_type"] == "netapp1"
        assert result["manifests"]["job_storage_init"] is False

    def test_pure_iscsi_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "pure",
                "backends": {"pure": _PURE_ISCSI_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["pure"]
        assert backend["volume_driver"] == "cinder.volume.drivers.pure.PureISCSIDriver"
        assert backend["san_ip"] == "10.0.0.2"
        assert backend["pure_api_token"] == "token123"
        assert backend["use_multipath_for_image_xfer"] is True
        assert backend["pure_eradicate_on_delete"] is True
        assert result["conf"]["enable_iscsi"] is True
        sc = result["pod"]["security_context"]
        assert sc["cinder_volume"]["container"]["cinder_volume"]["privileged"] is True
        assert sc["cinder_backup"]["container"]["cinder_backup"]["privileged"] is True
        assert result["pod"]["useHostNetwork"] == {"volume": True, "backup": True}

    def test_pure_fc_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "pure",
                "backends": {
                    "pure": {
                        "type": "pure",
                        "protocol": "fc",
                        "address": "10.0.0.3",
                        "api_token": "fc-token",
                    },
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        assert result["conf"]["backends"]["pure"]["volume_driver"] == (
            "cinder.volume.drivers.pure.PureFCDriver"
        )

    def test_pure_nvme_backend_without_transport(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "pure",
                "backends": {
                    "pure": {
                        "type": "pure",
                        "protocol": "nvme",
                        "address": "10.0.0.4",
                        "api_token": "nvme-token",
                    },
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        backend = result["conf"]["backends"]["pure"]
        assert backend["volume_driver"] == "cinder.volume.drivers.pure.PureNVMEDriver"
        assert "pure_nvme_transport" not in backend

    def test_pure_nvme_backend_with_transport(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "pure",
                "backends": {
                    "pure": {
                        "type": "pure",
                        "protocol": "nvme",
                        "address": "10.0.0.4",
                        "api_token": "nvme-token",
                        "transport": "roce",
                    },
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        assert result["conf"]["backends"]["pure"]["pure_nvme_transport"] == "roce"

    def test_storpool_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "sp",
                "backends": {"sp": _STORPOOL_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["sp"]
        assert (
            backend["volume_driver"] == "cinder.volume.drivers.storpool.StorPoolDriver"
        )
        assert backend["storpool_template"] == "hybrid-2ssd"
        assert backend["report_discard_supported"] is True
        assert result["pod"]["useHostNetwork"] == {"volume": True}
        mounts = result["pod"]["mounts"]["cinder_volume"]
        assert len(mounts["volumeMounts"]) == 2
        assert len(mounts["volumes"]) == 2

    def test_nimble_iscsi_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "nimble",
                "backends": {"nimble": _NIMBLE_ISCSI_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["nimble"]
        assert (
            backend["volume_driver"]
            == "cinder.volume.drivers.hpe.nimble.NimbleISCSIDriver"
        )
        assert backend["san_ip"] == "10.0.0.3"
        assert backend["san_login"] == "admin"
        assert backend["san_password"] == "secret"
        assert backend["nimble_subnet_label"] == "*"
        assert backend["use_multipath_for_image_xfer"] is True
        assert result["conf"]["enable_iscsi"] is True
        assert result["pod"]["useHostNetwork"] == {"volume": True}
        assert result["pod"]["security_context"] == _NIMBLE_POD_SECURITY_CONTEXT

    def test_nimble_backend_custom_subnet_label(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "nimble",
                "backends": {
                    "nimble": {
                        **_NIMBLE_ISCSI_BACKEND,
                        "nimble_subnet_label": "storage-prod",
                    }
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["nimble"]
        assert backend["nimble_subnet_label"] == "storage-prod"

    def test_nimble_with_rbd1_default_nulled_out(self):
        storage = {
            "images": {
                "default": "cinder_store",
                "backends": {
                    "rbd1": None,
                    "cinder_store": {"type": "cinder"},
                },
            },
            "volumes": {
                "default": "nimble1",
                "backends": {
                    "rbd1": None,
                    "nimble1": _NIMBLE_ISCSI_BACKEND,
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        assert result["conf"]["backends"]["rbd1"] is None
        assert result["storage"] == "nimble"
        assert result["manifests"]["job_storage_init"] is False
        assert result["conf"]["enable_iscsi"] is True

    def test_nimble_fc_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "nimble",
                "backends": {"nimble": _NIMBLE_FC_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)

        backend = result["conf"]["backends"]["nimble"]
        assert backend["volume_driver"] == (
            "cinder.volume.drivers.hpe.nimble.NimbleFCDriver"
        )
        assert backend["san_ip"] == "10.0.0.3"
        assert backend["san_login"] == "admin"
        assert backend["san_password"] == "secret"
        assert backend["nimble_subnet_label"] == "*"
        assert backend["use_multipath_for_image_xfer"] is True
        assert result["conf"]["enable_iscsi"] is True
        assert result["pod"]["useHostNetwork"] == {"volume": True}
        assert result["pod"]["security_context"] == _NIMBLE_POD_SECURITY_CONTEXT

    def test_no_backup(self):
        storage = {
            **DEFAULT_STORAGE,
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        assert result["manifests"]["deployment_backup"] is False
        assert result["manifests"]["job_backup_storage_init"] is False

    def test_no_backup_config(self):
        """When backups is omitted entirely, no backup keys are set."""
        storage = {
            "volumes": DEFAULT_STORAGE["volumes"],
        }
        result = storage_to_cinder_helm_values(storage)
        cinder_default = result["conf"]["cinder"]["DEFAULT"]
        assert "backup_driver" not in cinder_default
        assert "manifests" not in result

    def test_no_volumes_config(self):
        """When volumes is omitted, result has empty backends and no default."""
        result = storage_to_cinder_helm_values({})
        assert result["conf"]["backends"] == {}
        assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == ""
        assert result["conf"]["cinder"]["DEFAULT"]["default_volume_type"] is None

    def test_mixed_ceph_and_non_ceph_backends(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "powerstore": _POWERSTORE_BACKEND,
                },
            },
        }
        result = storage_to_cinder_helm_values(storage)

        assert result["storage"] == "ceph"
        assert "rbd1" in result["conf"]["backends"]
        assert "powerstore" in result["conf"]["backends"]
        assert result["conf"]["enable_iscsi"] is True
        assert (
            result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "rbd1,powerstore"
        )
        assert "cinder.volumes" in result["conf"]["ceph"]["pools"]
        # storage-init NOT disabled when ceph is present
        assert result.get("manifests", {}).get("job_storage_init") is not False

    def test_non_ceph_volumes_with_ceph_backup(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "powerstore",
                "backends": {"powerstore": _POWERSTORE_BACKEND},
            },
            "backup": DEFAULT_STORAGE["backup"],
        }
        result = storage_to_cinder_helm_values(storage)

        assert "ceph" in result["conf"]
        assert "backup" in result["conf"]["ceph"]["pools"]
        assert result["conf"]["ceph"]["pools"]["backup"]["app_name"] == "cinder-backup"
        assert result["conf"]["cinder"]["DEFAULT"]["backup_driver"] == (
            "cinder.backup.drivers.ceph.CephBackupDriver"
        )

    def test_non_ceph_dependencies_set(self):
        """Non-Ceph backends set trimmed dependency graph."""
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ps",
                "backends": {"ps": _POWERSTORE_BACKEND},
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        deps = result["dependencies"]["static"]
        for svc in ("api", "scheduler", "volume", "volume_usage_audit"):
            assert svc in deps
            assert "cinder-db-sync" in deps[svc]["jobs"]
            assert "cinder-ks-user" in deps[svc]["jobs"]
            assert "cinder-ks-endpoints" in deps[svc]["jobs"]
            assert "cinder-rabbit-init" in deps[svc]["jobs"]

    def test_multiple_non_ceph_backends(self):
        """Multiple non-Ceph backends: storage type from first, iscsi enabled."""
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ps",
                "backends": {
                    "ps": _POWERSTORE_BACKEND,
                    "pure": _PURE_ISCSI_BACKEND,
                },
            },
            "backup": {"type": "none"},
        }
        result = storage_to_cinder_helm_values(storage)
        # First backend sets storage type
        assert result["storage"] == "powerstore"
        assert result["conf"]["enable_iscsi"] is True
        assert "ps" in result["conf"]["backends"]
        assert "pure" in result["conf"]["backends"]
        assert result["conf"]["cinder"]["DEFAULT"]["enabled_backends"] == "ps,pure"


class TestStorageToGlanceHelmValues:
    def test_single_rbd_backend(self):
        result = storage_to_glance_helm_values(DEFAULT_STORAGE)
        assert result["storage"] == "rbd"
        glance_store = result["conf"]["glance"]["glance_store"]
        assert glance_store["rbd_store_pool"] == "glance.images"
        assert glance_store["rbd_store_user"] == "glance"
        assert glance_store["rbd_store_ceph_conf"] == "/etc/ceph/ceph.conf"
        assert glance_store["rbd_store_chunk_size"] == 8
        # Single-backend includes pool settings
        assert glance_store["rbd_store_replication"] == 3
        assert glance_store["rbd_store_crush_rule"] == "replicated_rule"

    def test_single_rbd_no_enabled_backends_key(self):
        """Single backend mode does not set DEFAULT/enabled_backends."""
        result = storage_to_glance_helm_values(DEFAULT_STORAGE)
        assert "DEFAULT" not in result["conf"]["glance"]

    def test_multi_backend_with_cinder(self):
        storage = {
            **DEFAULT_STORAGE,
            "images": {
                "default": "rbd1",
                "backends": {
                    "rbd1": {
                        "type": "rbd",
                        "pool": "glance.images",
                        "user": "glance",
                    },
                    "cinder_store": {
                        "type": "cinder",
                    },
                },
            },
        }
        result = storage_to_glance_helm_values(storage)

        glance_conf = result["conf"]["glance"]
        assert "rbd1:rbd" in glance_conf["DEFAULT"]["enabled_backends"]
        assert "cinder_store:cinder" in glance_conf["DEFAULT"]["enabled_backends"]
        assert glance_conf["glance_store"]["default_backend"] == "rbd1"
        assert glance_conf["rbd1"]["rbd_store_pool"] == "glance.images"
        # Multi-backend rbd config does NOT include pool settings
        assert "rbd_store_replication" not in glance_conf["rbd1"]
        assert "rbd_store_crush_rule" not in glance_conf["rbd1"]
        assert (
            glance_conf["cinder_store"]["cinder_catalog_info"]
            == "volumev3::internalURL"
        )
        assert (
            result["pod"]["security_context"]["glance"]["container"]["glance_api"][
                "privileged"
            ]
            is True
        )

    def test_multi_backend_rbd_only(self):
        """Multiple RBD backends still use multi-backend mode."""
        storage = {
            **DEFAULT_STORAGE,
            "images": {
                "default": "rbd1",
                "backends": {
                    "rbd1": {
                        "type": "rbd",
                        "pool": "glance.images",
                        "user": "glance",
                    },
                    "rbd2": {
                        "type": "rbd",
                        "pool": "glance.images.ssd",
                        "user": "glance-ssd",
                    },
                },
            },
        }
        result = storage_to_glance_helm_values(storage)
        glance_conf = result["conf"]["glance"]
        assert "rbd1:rbd" in glance_conf["DEFAULT"]["enabled_backends"]
        assert "rbd2:rbd" in glance_conf["DEFAULT"]["enabled_backends"]
        assert glance_conf["glance_store"]["default_backend"] == "rbd1"
        assert glance_conf["rbd1"]["rbd_store_pool"] == "glance.images"
        assert glance_conf["rbd2"]["rbd_store_pool"] == "glance.images.ssd"

    def test_single_cinder_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "images": {
                "default": "cinder_store",
                "backends": {
                    "cinder_store": {
                        "type": "cinder",
                    },
                },
            },
        }
        result = storage_to_glance_helm_values(storage)
        # No rbd storage type
        assert "storage" not in result
        assert result["pod"]["useHostNetwork"] == {"api": True}
        # Single-backend cinder: no glance_store config set (no rbd pool)
        assert "glance_store" not in result.get("conf", {}).get("glance", {})

    def test_no_images_config(self):
        """When images is omitted, conf key is removed."""
        result = storage_to_glance_helm_values({})
        assert "conf" not in result


class TestStorageToServiceImageDiskFormat:
    @pytest.fixture
    def cinder_storage(self):
        return {
            **DEFAULT_STORAGE,
            "images": {
                "default": "cinder_store",
                "backends": {"cinder_store": {"type": "cinder"}},
            },
        }

    def test_defaults_to_qcow2_for_rbd_images(self):
        assert storage_to_service_image_disk_format(DEFAULT_STORAGE) == "qcow2"

    def test_defaults_to_qcow2_without_images_config(self):
        storage = {**DEFAULT_STORAGE, "images": None}
        assert storage_to_service_image_disk_format(storage) == "qcow2"

    @pytest.mark.parametrize("disk_formats", [None, "raw", "raw,qcow2"])
    def test_uses_raw_when_cinder_is_the_default_image_backend(
        self, cinder_storage, disk_formats
    ):
        assert (
            storage_to_service_image_disk_format(cinder_storage, disk_formats) == "raw"
        )

    def test_prefers_default_cinder_over_available_rbd(self, cinder_storage):
        cinder_storage["images"]["backends"].update(
            DEFAULT_STORAGE["images"]["backends"]
        )
        assert (
            storage_to_service_image_disk_format(cinder_storage, "qcow2,raw") == "raw"
        )

    def test_does_not_fall_back_to_qcow2_with_cinder(self, cinder_storage):
        with pytest.raises(
            AnsibleFilterError, match="must allow raw for the default service image"
        ):
            storage_to_service_image_disk_format(cinder_storage, "qcow2")

    @pytest.mark.parametrize(
        ("disk_formats", "expected"),
        [
            ("raw,iso,aki,ari", "raw"),
            ("raw, qcow2 ,iso", "qcow2"),
            (["raw", "iso"], "raw"),
            ({"type": "csv", "values": ["raw", "qcow2"]}, "qcow2"),
            ({"type": "csv", "values": ["raw"]}, "raw"),
        ],
    )
    def test_respects_the_configured_glance_allowlist(self, disk_formats, expected):
        assert (
            storage_to_service_image_disk_format(DEFAULT_STORAGE, disk_formats)
            == expected
        )

    @pytest.mark.parametrize("disk_formats", ["iso", "", []])
    def test_rejects_an_allowlist_without_a_compatible_default(self, disk_formats):
        with pytest.raises(
            AnsibleFilterError,
            match="must allow qcow2 or raw for the default service image",
        ):
            storage_to_service_image_disk_format(DEFAULT_STORAGE, disk_formats)

    @pytest.mark.parametrize("disk_formats", [42, ["raw", False], {"type": "csv"}])
    def test_rejects_invalid_allowlist_shapes(self, disk_formats):
        with pytest.raises(AnsibleFilterError, match="Glance disk_formats must be"):
            storage_to_service_image_disk_format(DEFAULT_STORAGE, disk_formats)

    def test_uses_raw_when_cinder_default_masks_inherited_rbd_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "images": {
                "default": "cinder_store",
                "backends": {
                    "rbd1": None,
                    "cinder_store": {"type": "cinder"},
                },
            },
        }
        assert storage_to_service_image_disk_format(storage) == "raw"

    def test_keeps_qcow2_when_cinder_is_not_the_default_image_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "images": {
                "default": "rbd1",
                "backends": {
                    **DEFAULT_STORAGE["images"]["backends"],
                    "cinder_store": {"type": "cinder"},
                },
            },
        }
        assert storage_to_service_image_disk_format(storage) == "qcow2"


class TestStorageToNovaHelmValues:
    def test_rbd_ephemeral(self):
        result = storage_to_nova_helm_values(DEFAULT_STORAGE)
        assert result["conf"]["ceph"]["enabled"] is True
        libvirt = result["conf"]["nova"]["libvirt"]
        assert libvirt["images_type"] == "rbd"
        assert libvirt["images_rbd_pool"] == "vms"
        assert libvirt["images_rbd_ceph_conf"] == "/etc/ceph/ceph.conf"
        assert libvirt["rbd_user"] == "cinder"
        assert libvirt["rbd_secret_uuid"] == "457eb676-33da-42ec-9a8c-9293d545c337"
        assert result["manifests"]["job_storage_init"] is True
        assert result["rbd_pool"]["app_name"] == "nova-vms"
        assert result["rbd_pool"]["replication"] == 3
        assert result["rbd_pool"]["crush_rule"] == "replicated_rule"
        assert result["rbd_pool"]["chunk_size"] == 8

    def test_local_ephemeral(self):
        storage = {
            **DEFAULT_STORAGE,
            "ephemeral": {"type": "local"},
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is True
        assert result["conf"]["nova"]["libvirt"]["images_type"] == "qcow2"
        assert "manifests" not in result
        assert "rbd_pool" not in result

    def test_no_ephemeral_config(self):
        """When ephemeral is omitted and volumes are all Ceph, no conf set."""
        result = storage_to_nova_helm_values(
            {
                "volumes": DEFAULT_STORAGE["volumes"],
            }
        )
        assert "ceph" not in result.get("conf", {})
        assert "nova" not in result.get("conf", {})

    def test_no_ephemeral_no_volumes(self):
        """Completely empty storage produces empty result."""
        result = storage_to_nova_helm_values({})
        assert result == {}

    def test_iscsi_from_volume_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ps",
                "backends": {"ps": _POWERSTORE_BACKEND},
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["enable_iscsi"] is True

    @pytest.mark.parametrize(
        "backend",
        [
            _NETAPP_ISCSI_BACKEND,
            {**_NETAPP_ISCSI_BACKEND, "protocol": "fc"},
            {
                **_NETAPP_ISCSI_BACKEND,
                "protocol": "nfs",
                "nfs_shares_config": ["10.0.0.20:/cinder"],
            },
        ],
    )
    def test_iscsi_from_netapp_volume_backend(self, backend):
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "netapp",
                "backends": {"netapp": backend},
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is False
        assert result["conf"]["enable_iscsi"] is True

    def test_rbd_volumes_no_iscsi(self):
        """RBD-only volumes do not set enable_iscsi."""
        result = storage_to_nova_helm_values(DEFAULT_STORAGE)
        assert result["conf"].get("enable_iscsi") is None

    def test_mixed_ceph_ephemeral_and_non_ceph_volumes(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "powerstore": _POWERSTORE_BACKEND,
                },
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is True
        assert result["conf"]["nova"]["libvirt"]["images_type"] == "rbd"
        assert result["conf"]["nova"]["libvirt"]["volume_use_multipath"] is True
        assert result["conf"]["enable_iscsi"] is True

    def test_local_ephemeral_with_non_ceph_volumes(self):
        """Local ephemeral + non-Ceph volumes: ceph disabled, iscsi enabled."""
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "ps",
                "backends": {"ps": _POWERSTORE_BACKEND},
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is False
        assert result["conf"]["nova"]["libvirt"]["images_type"] == "qcow2"
        assert result["conf"]["nova"]["libvirt"]["volume_use_multipath"] is True
        assert result["conf"]["enable_iscsi"] is True

    @pytest.mark.parametrize(
        "backend",
        [
            _POWERSTORE_BACKEND,
            _NETAPP_ISCSI_BACKEND,
            {**_NETAPP_ISCSI_BACKEND, "protocol": "fc"},
            _PURE_ISCSI_BACKEND,
            {
                "type": "pure",
                "protocol": "nvme",
                "address": "10.0.0.4",
                "api_token": "nvme-token",
            },
            _NIMBLE_ISCSI_BACKEND,
        ],
    )
    def test_san_volumes_enable_nova_multipath(self, backend):
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "san",
                "backends": {"san": backend},
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["nova"]["libvirt"]["volume_use_multipath"] is True

    def test_netapp_nfs_volumes_do_not_enable_nova_multipath(self):
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "netapp",
                "backends": {
                    "netapp": {
                        **_NETAPP_ISCSI_BACKEND,
                        "protocol": "nfs",
                        "nfs_shares_config": ["10.0.0.20:/cinder"],
                    },
                },
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["enable_iscsi"] is True
        assert "volume_use_multipath" not in result["conf"]["nova"]["libvirt"]

    def test_storpool_volumes_do_not_enable_nova_multipath(self):
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "sp",
                "backends": {"sp": _STORPOOL_BACKEND},
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["enable_iscsi"] is True
        assert "volume_use_multipath" not in result["conf"]["nova"]["libvirt"]

    def test_rbd_volumes_do_not_enable_nova_multipath(self):
        result = storage_to_nova_helm_values(DEFAULT_STORAGE)
        assert "volume_use_multipath" not in result["conf"]["nova"]["libvirt"]

    @pytest.mark.parametrize(
        ("first_backend", "second_backend"),
        [
            (_STORPOOL_BACKEND, _POWERSTORE_BACKEND),
            (
                {
                    **_NETAPP_ISCSI_BACKEND,
                    "protocol": "nfs",
                    "nfs_shares_config": ["10.0.0.20:/cinder"],
                },
                _NETAPP_ISCSI_BACKEND,
            ),
        ],
    )
    def test_mixed_non_multipath_then_san_enables_nova_multipath(
        self, first_backend, second_backend
    ):
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "first",
                "backends": {
                    "first": first_backend,
                    "second": second_backend,
                },
            },
        }
        result = storage_to_nova_helm_values(storage)
        assert result["conf"]["enable_iscsi"] is True
        assert result["conf"]["nova"]["libvirt"]["volume_use_multipath"] is True


class TestStorageToLibvirtHelmValues:
    def test_default_ceph(self):
        result = storage_to_libvirt_helm_values(DEFAULT_STORAGE)
        assert result["conf"]["ceph"]["enabled"] is True
        assert result["conf"]["ceph"]["cinder"]["user"] == "cinder"
        assert (
            result["conf"]["ceph"]["cinder"]["secret_uuid"]
            == "457eb676-33da-42ec-9a8c-9293d545c337"
        )

    def test_additional_users_for_ec_backend(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "rbd_ec": _EC_BACKEND,
                },
            },
        }
        result = storage_to_libvirt_helm_values(storage)
        additional = result["conf"]["ceph"]["additional_users"]
        assert len(additional) == 1
        assert additional[0]["user"] == "cinder-ec"
        assert additional[0]["secret_uuid"] == "808c5658-7c46-4818-8f26-82a217e3a57a"
        assert additional[0]["secret_name"] == "cinder-volume-rbd-keyring-rbd-ec"

    def test_multiple_additional_users(self):
        """Multiple non-default RBD backends produce multiple additional_users."""
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "rbd2": {
                        "type": "rbd",
                        "pool": "cinder.ssd",
                        "user": "cinder-ssd",
                        "secret_uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                    },
                    "rbd3": {
                        "type": "rbd",
                        "pool": "cinder.nvme",
                        "user": "cinder-nvme",
                        "secret_uuid": "11111111-2222-3333-4444-555555555555",
                    },
                },
            },
        }
        result = storage_to_libvirt_helm_values(storage)
        assert result["conf"]["ceph"]["cinder"]["user"] == "cinder"
        additional = result["conf"]["ceph"]["additional_users"]
        assert len(additional) == 2
        users = {u["user"] for u in additional}
        assert users == {"cinder-ssd", "cinder-nvme"}

    def test_duplicate_libvirt_secret_is_not_repeated(self):
        storage = {
            "volumes": {
                "default": "ceph",
                "backends": {
                    "ceph": {
                        "type": "rbd",
                        "pool": "vms",
                        "user": "cinder",
                        "secret_uuid": "af49f2ad-75fc-4a0c-8ec0-f6e35bac5413",
                    },
                    "ecpool": {
                        "type": "rbd-ec",
                        "pool": "ecpool_metadata",
                        "data_pool": "ecpool",
                        "user": "ec-pool",
                        "secret_uuid": "0a5880da-fae4-469e-9d3c-b64c12030c9d",
                        "metadata_replication": 3,
                        "erasure_coded": {
                            "k": 3,
                            "m": 2,
                            "failure_domain": "host",
                        },
                    },
                    "rust": {
                        "type": "rbd",
                        "pool": "vms_hdd",
                        "user": "cinder",
                        "secret_uuid": "af49f2ad-75fc-4a0c-8ec0-f6e35bac5413",
                    },
                },
            },
        }

        result = storage_to_libvirt_helm_values(storage)

        assert result["conf"]["ceph"]["cinder"]["user"] == "cinder"
        additional = result["conf"]["ceph"]["additional_users"]
        assert len(additional) == 1
        assert additional[0]["user"] == "ec-pool"
        assert additional[0]["secret_name"] == "cinder-volume-rbd-keyring-ecpool"

    def test_libvirt_renamed_default_rbd_masks_rbd1(self):
        storage = {
            "volumes": {
                "default": "ceph",
                "backends": {
                    "rbd1": None,
                    "ceph": {
                        "type": "rbd",
                        "pool": "vms",
                        "user": "cinder",
                        "secret_uuid": "af49f2ad-75fc-4a0c-8ec0-f6e35bac5413",
                    },
                    "ecpool": {
                        "type": "rbd-ec",
                        "pool": "ecpool_metadata",
                        "data_pool": "ecpool",
                        "user": "ec-pool",
                        "secret_uuid": "0a5880da-fae4-469e-9d3c-b64c12030c9d",
                        "metadata_replication": 3,
                        "erasure_coded": {
                            "k": 2,
                            "m": 2,
                            "failure_domain": "host",
                        },
                    },
                },
            },
        }

        result = storage_to_libvirt_helm_values(storage)

        assert result["conf"]["ceph"]["cinder"]["user"] == "cinder"
        additional = result["conf"]["ceph"]["additional_users"]
        assert len(additional) == 1
        assert additional[0]["user"] == "ec-pool"
        assert additional[0]["secret_name"] == "cinder-volume-rbd-keyring-ecpool"

    def test_no_ceph(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ps",
                "backends": {"ps": _POWERSTORE_BACKEND},
            },
            "ephemeral": {"type": "local"},
        }
        result = storage_to_libvirt_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is False
        assert "cinder" not in result["conf"]["ceph"]
        assert "additional_users" not in result["conf"]["ceph"]

    def test_mixed_ceph_and_non_ceph_volumes(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "powerstore": _POWERSTORE_BACKEND,
                },
            },
        }
        result = storage_to_libvirt_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is True
        assert result["conf"]["ceph"]["cinder"]["user"] == "cinder"
        # Non-ceph backend does not produce additional_users
        assert "additional_users" not in result["conf"]["ceph"]

    def test_ephemeral_rbd_only_no_volumes(self):
        """Ephemeral RBD with no volumes: ceph enabled but no cinder key."""
        storage = {
            "ephemeral": DEFAULT_STORAGE["ephemeral"],
        }
        result = storage_to_libvirt_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is True
        assert "cinder" not in result["conf"]["ceph"]

    def test_no_volumes_no_ephemeral(self):
        """Completely empty: ceph disabled."""
        result = storage_to_libvirt_helm_values({})
        assert result["conf"]["ceph"]["enabled"] is False

    def test_ephemeral_rbd_with_non_ceph_volumes(self):
        """Ephemeral RBD + non-Ceph volumes: ceph enabled from ephemeral."""
        storage = {
            "ephemeral": DEFAULT_STORAGE["ephemeral"],
            "volumes": {
                "default": "ps",
                "backends": {"ps": _POWERSTORE_BACKEND},
            },
        }
        result = storage_to_libvirt_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is True
        # No cinder key because no ceph volume backends
        assert "cinder" not in result["conf"]["ceph"]

    def test_netapp_volumes_no_ceph(self):
        storage = {
            "ephemeral": {"type": "local"},
            "volumes": {
                "default": "netapp",
                "backends": {"netapp": _NETAPP_ISCSI_BACKEND},
            },
        }
        result = storage_to_libvirt_helm_values(storage)
        assert result["conf"]["ceph"]["enabled"] is False
        assert "cinder" not in result["conf"]["ceph"]
        assert "additional_users" not in result["conf"]["ceph"]


class TestStorageToCephProvisionersHelmValues:
    def test_no_ec_backends(self):
        result = storage_to_ceph_provisioners_helm_values(DEFAULT_STORAGE)
        assert result == {}

    def test_no_volumes_config(self):
        result = storage_to_ceph_provisioners_helm_values({})
        assert result == {}

    def test_ec_backend_generates_client_conf(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "rbd_ec": _EC_BACKEND,
                },
            },
        }
        result = storage_to_ceph_provisioners_helm_values(storage)
        client = result["conf"]["ceph"]["client.cinder-ec"]
        assert client["rbd default data pool"] == "cinder.volumes.ec.data"

    def test_ec_custom_data_pool(self):
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "rbd1",
                "backends": {
                    "rbd1": DEFAULT_STORAGE["volumes"]["backends"]["rbd1"],
                    "rbd_ec": {**_EC_BACKEND, "data_pool": "custom-data"},
                },
            },
        }
        result = storage_to_ceph_provisioners_helm_values(storage)
        client = result["conf"]["ceph"]["client.cinder-ec"]
        assert client["rbd default data pool"] == "custom-data"

    def test_multiple_ec_backends(self):
        """Multiple EC backends each generate their own client conf."""
        storage = {
            **DEFAULT_STORAGE,
            "volumes": {
                "default": "ec1",
                "backends": {
                    "ec1": _EC_BACKEND,
                    "ec2": {
                        **_EC_BACKEND,
                        "pool": "cinder.volumes.ec2",
                        "user": "cinder-ec2",
                        "secret_uuid": "11111111-2222-3333-4444-555555555555",
                    },
                },
            },
        }
        result = storage_to_ceph_provisioners_helm_values(storage)
        assert "client.cinder-ec" in result["conf"]["ceph"]
        assert "client.cinder-ec2" in result["conf"]["ceph"]
        assert result["conf"]["ceph"]["client.cinder-ec2"]["rbd default data pool"] == (
            "cinder.volumes.ec2.data"
        )


class TestStorageUsesCeph:
    @pytest.mark.parametrize(
        "storage, expected",
        [
            ({}, False),
            (DEFAULT_STORAGE, True),
            ({"images": DEFAULT_STORAGE["images"]}, True),
            (
                {
                    "volumes": {
                        "default": "rbd-ec",
                        "backends": {"rbd-ec": _EC_BACKEND},
                    }
                },
                True,
            ),
            ({"backup": DEFAULT_STORAGE["backup"]}, True),
            ({"ephemeral": DEFAULT_STORAGE["ephemeral"]}, True),
            (
                {
                    "images": {
                        "default": "cinder",
                        "backends": {"cinder": {"type": "cinder"}},
                    },
                    "volumes": {
                        "default": "powerstore",
                        "backends": {"powerstore": _POWERSTORE_BACKEND},
                    },
                    "backup": {"type": "none"},
                    "ephemeral": {"type": "local"},
                },
                False,
            ),
            (
                {
                    "images": {
                        "default": "cinder",
                        "backends": {"cinder": {"type": "cinder"}},
                    },
                    "volumes": {
                        "default": "netapp",
                        "backends": {"netapp": _NETAPP_ISCSI_BACKEND},
                    },
                    "backup": {"type": "none"},
                    "ephemeral": {"type": "local"},
                },
                False,
            ),
        ],
    )
    def test_detects_rbd_storage(self, storage, expected):
        assert storage_uses_ceph(storage) is expected


class TestFilterModule:
    def test_returns_all_filters(self):
        fm = FilterModule()
        filters = fm.filters()
        assert set(filters.keys()) == {
            "storage_uses_ceph",
            "storage_to_cinder_helm_values",
            "storage_to_glance_helm_values",
            "storage_to_service_image_disk_format",
            "storage_to_nova_helm_values",
            "storage_to_libvirt_helm_values",
            "storage_to_ceph_provisioners_helm_values",
        }
        for name, func in filters.items():
            assert callable(func)
