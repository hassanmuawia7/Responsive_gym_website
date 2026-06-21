"""
Centralized access control and scoped querysets for customer/trainer data isolation.
"""

from __future__ import annotations

from django.db.models import Q, QuerySet

from .models import Customer, Resource, ResourceShare, Trainer, TrainerAssignment


def get_active_trainer_assignment(customer: Customer) -> TrainerAssignment | None:
  try:
    assignment = customer.trainer_assignment
    if assignment.is_active:
      return assignment
  except TrainerAssignment.DoesNotExist:
    pass
  return None


def customer_has_premium_access(customer: Customer) -> bool:
  subscription = getattr(customer, 'subscription', None)
  return bool(
    subscription
    and subscription.is_active
    and subscription.plan.premium_content
  )


def get_customer_accessible_resources(customer: Customer) -> QuerySet:
  """
  Customers may only see:
  - resources explicitly shared with them via ResourceShare, or
  - platform-wide public resources (admin-owned, no trainer).
  Premium resources additionally require an active premium subscription.
  """
  access_filter = Q(shares__customer=customer) | Q(
    trainer__isnull=True,
    is_public=True,
  )
  resources = (
    Resource.objects.filter(is_active=True)
    .filter(access_filter)
    .distinct()
    .order_by('-created_at')
  )

  if customer_has_premium_access(customer):
    return resources
  return resources.filter(is_premium=False)


def customer_can_access_resource(customer: Customer, resource: Resource) -> bool:
  if not resource.is_active:
    return False

  if resource.is_premium and not customer_has_premium_access(customer):
    return False

  if ResourceShare.objects.filter(resource=resource, customer=customer).exists():
    return True

  return bool(resource.trainer_id is None and resource.is_public)


def share_resource_with_customers(resource: Resource, customers) -> int:
  """Create share records for the given customers. Returns count of new shares."""
  shared_count = 0
  for customer in customers:
    _, created = ResourceShare.objects.get_or_create(
      resource=resource,
      customer=customer,
    )
    if created:
      shared_count += 1
  return shared_count


def share_resource_with_trainer_clients(resource: Resource, trainer: Trainer) -> int:
  customer_ids = TrainerAssignment.objects.filter(
    trainer=trainer,
    is_active=True,
  ).values_list('customer_id', flat=True)
  customers = Customer.objects.filter(id__in=customer_ids)
  return share_resource_with_customers(resource, customers)


def get_trainer_resources(trainer: Trainer) -> QuerySet:
  return Resource.objects.filter(is_active=True, trainer=trainer).order_by('-created_at')


def customer_can_rate_trainer(customer: Customer, trainer: Trainer) -> bool:
  assignment = get_active_trainer_assignment(customer)
  return bool(assignment and assignment.trainer_id == trainer.id)


def trainer_can_access_customer(trainer: Trainer, customer: Customer) -> bool:
  return TrainerAssignment.objects.filter(
    trainer=trainer,
    customer=customer,
    is_active=True,
  ).exists()
