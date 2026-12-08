from django.urls import path

from . import views

urlpatterns = [
    path("me/", views.MyRankingsView.as_view(), name="my-rankings"),
    path("me/history/", views.MyRankHistoryView.as_view(), name="my-rank-history"),
    path("leaderboard/", views.LeaderboardView.as_view(), name="leaderboard"),
    path("recompute/", views.RecomputeView.as_view(), name="rankings-recompute"),
    path("runs/", views.RunListView.as_view(), name="rankings-runs"),
]
