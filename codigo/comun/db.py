"""Expresiones de PostgreSQL usadas en restricciones."""
from django.contrib.postgres.fields import DateRangeField, DateTimeRangeField
from django.db import models


class TsTzRange(models.Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class DateRange(models.Func):
    function = "DATERANGE"
    output_field = DateRangeField()
