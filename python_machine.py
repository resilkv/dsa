class Policy(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "active","Active"
        EXPIRED = "expired","Expired"
        CANCELLED = "cancelled","Cancelled"

        
    policy_number = models.CharField(unique=True,max_length=250)
    holder_name = models.CharField(max_length=250)
    premium = models.DecimalField(max_digits=10,decimal_places=2)
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()
    status = models.CharField(max_length=10,choices=Status.choices,db_index=True)

    class Meta:
        ordering = ['-id']


class PolicySerilizer(serializer.ModelSerializer):

    class Meta:
        model = Policy
        fields = '__all__'
        read_only_fields =["status"]

    def validate_premium(self,val):
        if val <= 0:
            raise serializers.ValidationError("premium must be positive")

    def validate(self,attrs):
        start_date = attrs.get('start_date',getattr(self.instance,"start_date",None))
        end_date = attrs.get('end_date',getattr(self.instance,"end_date",None))

        if end_date<start_date:
            raise serializers.ValidationError('error':"Stat date must be less than end date")

        return attrs

class PolicyAPI(viewsets.ModelViewSet):

    queryset = Policy.objects.all()
    serializer_class = PolicySerilizer
    pagination_class = PageNumberPagination
    filter_backend = [DjangoFilterBackend]
    filterset_fields = ["status"]

    def post(self,request):

        try:

            serializer = PolicySerilizer(data =request.data)

            if serializer.is_valid():
                serializer.save()
                return Response({
                    "status":True,
                    "data" :serializer.data,
                    "status_code":"200"}
                )
            else:
                return Response({
                    "status":403,
                    "errors":serializer.errors}
                )
        except Exception as e:
            return Response({
                "status" : 500,
                "error" : str(e)
            })
    
    
    def get(self,request,*arg,**kwrg):

        status = request.GET.get('status')
        queryset = self.queryset()
        limit = request.GET.get('limit')
        if status:
            queryset = queryset.filter(status=status)
        if limit:
            queryset = queryset[:limit]
        serializer = PolicySerilizer(queryset,many=True).data
        return Response {
                "status":True,
                "data" :serializer.data,
                "status_code":"200"
            }
    @action(detail=True,method=['post'])
    def post(self,request,id):

        with transaction.atomic():
            policy = (Policy.objects.select_for_update(),pk=id)
            if policy.status != Policy.Status.ACTIVE:
                return Response({
                    "detail":"Only active can be cancelled"
                })
            policy.status = Policy.Status.CANCELLED
            policy.save(update_fields=["status"])
        return Response(self.get_serializer(policy).data)


class PolicyTest(APITestCase):
    def payload(self,**kw):
        now = timezone.now()
        data = {"policy_number": "P1", "holder_name": "A", "premium": "100.00",
                "start_date": now, "end_date": now + timedelta(days=365)}
        data.update(kw)
        return data

    def test_create_ok(self):
        r= self.client.post("/policies",self.payload(),format="json")
        self.assertEqual(r.status_code,201)


class ReminderLog(models.Model):
    
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name="reminders")
    expiry = models.DateTimeField()  # snapshot of policy.end_date
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueContraint(fields=["policy","expiry"])
        ]


class ReminderTask(Task):
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        # runs only after retries are exhausted
        ReminderLog.objects.filter(
            policy_id=args[0], status=ReminderLog.Status.PENDING
        ).update(status=ReminderLog.Status.FAILED, last_error=str(exc))

@shared_task(
    bind=True,
    base=ReminderTask,
    autoretry_for=(SMTPException,ConnectionError,TimeoutError),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5
)
def send_renwal_reminder(self,policy_id):
    policy = Policy.objects.get(pk=policy_id)
    with transaction.atomic():
        log,_ = ReminderLog.objects.select_for_update().get_or_create(policy=policy,expiry=policy.end_date)

        if log.status == ReminderLog.Status.SENT:
            return "already_sent"    
        log.attempt +=1
        log.save(update_fields["attempts"])

        send_mail(
            subject="Your policy is expiring soon",
            message=f"Hi {policy.holder_name}, policy {policy.policy_number} expires on {policy.end_date:%d %b %Y}.",
            from_email=None,
            recipient_list=[policy.holder_email],
        )
        ReminderLog.objects.filter(pk=log.pk).update(
            status=ReminderLog.Status.SENT, sent_at=timezone.now(), last_error=""
        )
        return "sent"

RATE_LIMIT_SECONDS = 24 * 60 * 60
from django.core.cache import cache


@shared_task
def enqueue_renewal_reminder():
    now=timezone.now()
    ids = Policy.objects.filter(
        status=Policy.Status.ACTIVE,
        end_date__gt=now,
        end_date__lte=now + timedelta(days=7),
    ).exclude(
        reminders__status=ReminderLog.Status.SENT,
        reminders__expiry=models.F("end_date"),
    ).values_list("id", flat=True)

    queue = 0
    for pid in ids.iterator():
        if cache.add(f"renewal_reminder:{pid}",1,timeout=RATE_LIMIT_SECONDS):
            send_renwal_reminder.delay(pid)
            queue +=1

    return queue
