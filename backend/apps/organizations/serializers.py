import re

from rest_framework import serializers

from .logo import data_url
from .models import Organization

MAX_ADDRESS, MAX_ADDRESS_LINES = 300, 4          # what fits at the top of an A5 slip


class OrganizationSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField()                                       # G33-1: a data: URL, or null

    class Meta:
        model  = Organization
        fields = ["id", "name", "invoice_code", "phone", "address", "logo", "plan", "is_active", "created_at"]
        read_only_fields = ["id", "plan", "is_active", "created_at"]

    def get_logo(self, organization):
        return data_url(organization)


class OrganizationSettingsUpdateSerializer(serializers.ModelSerializer):
    """What an owner or admin may change about their own company. Never plan or
    is_active — those are platform decisions, not self-service.
    The logo has its own address (views.MyLogoView)."""
    class Meta:
        model  = Organization
        fields = ["name", "invoice_code", "phone", "address"]
        extra_kwargs = {"name": {"error_messages": {"blank": "Nama perusahaan wajib diisi.",
                                                    "null": "Nama perusahaan wajib diisi.",
                                                    "max_length": "Nama perusahaan paling panjang 200 huruf."}},
                        "phone": {"error_messages": {"max_length": "Telepon paling panjang 30 karakter."}}}

    def validate_name(self, value):
        value = " ".join(value.split())                      # one line: it is also in the subject of the PIN email
        if not any(c.isalnum() for c in value):
            raise serializers.ValidationError("Nama perusahaan wajib diisi.")
        return value

    def validate_phone(self, value):
        value = " ".join(value.split())
        if value and (not re.fullmatch(r"[0-9+()\-./, ]+", value) or sum(c.isdigit() for c in value) < 5):
            raise serializers.ValidationError("Telepon belum benar. Pakai angka, mis. 0771 123456.")
        return value

    def validate_address(self, value):
        lines = [" ".join(line.split()) for line in value.splitlines()]
        lines = [line for line in lines if line]
        value = "\n".join(lines)
        if len(lines) > MAX_ADDRESS_LINES or len(value) > MAX_ADDRESS:
            raise serializers.ValidationError(
                f"Alamat terlalu panjang untuk slip gaji: paling banyak {MAX_ADDRESS_LINES} baris, {MAX_ADDRESS} huruf.")
        return value

    def validate_invoice_code(self, value):
        value = value.strip().upper()
        if value and not re.match(r"^[A-Z0-9]{1,10}$", value):
            raise serializers.ValidationError("Kode invoice hanya boleh huruf dan angka, maksimal 10 karakter.")
        return value
