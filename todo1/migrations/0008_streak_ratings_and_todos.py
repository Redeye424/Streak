import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('todo1', '0007_remove_pushsubscription_user_remove_todo_user_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='streak',
            name='rating_enabled',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='streak',
            name='rating_min',
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddField(
            model_name='streak',
            name='rating_max',
            field=models.PositiveSmallIntegerField(default=5),
        ),
        migrations.AddField(
            model_name='streakcompletion',
            name='rating',
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='Todo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=200)),
                ('created_on', models.DateField(default=django.utils.timezone.localdate)),
                ('repeat', models.CharField(choices=[('none', 'Does not repeat'), ('daily', 'Every day'), ('weekly', 'Certain weekdays'), ('monthly', 'Every month')], default='none', max_length=10)),
                ('repeat_weekdays', models.CharField(blank=True, default='', max_length=20)),
                ('repeat_month_day', models.PositiveSmallIntegerField(blank=True, null=True)),
                ('occurrence_date', models.DateField(blank=True, null=True)),
                ('manual_done', models.BooleanField(default=False)),
                ('external_progress', models.PositiveSmallIntegerField(default=0)),
                ('link_name', models.CharField(blank=True, default='', max_length=100)),
                ('link_url', models.URLField(blank=True, default='')),
                ('link_token', models.CharField(blank=True, db_index=True, default='', max_length=64)),
                ('link_streak', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='linked_todos', to='todo1.streak')),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='todos', to='todo1.profile')),
            ],
        ),
        migrations.CreateModel(
            name='TodoPart',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=200)),
                ('done', models.BooleanField(default=False)),
                ('position', models.PositiveSmallIntegerField(default=0)),
                ('todo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='parts', to='todo1.todo')),
            ],
            options={
                'ordering': ['position', 'id'],
            },
        ),
        migrations.CreateModel(
            name='TodoCompletion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('occurrence_date', models.DateField()),
                ('done_on', models.DateField()),
                ('todo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='completions', to='todo1.todo')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('todo', 'occurrence_date'), name='unique_todo_occurrence')],
            },
        ),
    ]
