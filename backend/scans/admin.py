from django.contrib import admin

from .models import Issue, IssueElement, IssueSuggestion, Scan

admin.site.register([Scan, Issue, IssueElement, IssueSuggestion])
