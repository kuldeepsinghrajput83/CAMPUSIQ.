from django.contrib import admin

from .models import RankHistory, RankingRun

admin.site.register(RankingRun)
admin.site.register(RankHistory)
