import json

from services.mitigation_service import generate_mitigations
from services.recommendation_service import generate_recommendations
from tests.sample_data import (
    ASSESSMENT_DATA,
    MARKET_DATA,
    PROJECT_DATA,
)


def main():
    recommendations = generate_recommendations(
        project_data=PROJECT_DATA,
        assessment_data=ASSESSMENT_DATA,
        market_data=MARKET_DATA,
    )

    mitigations = generate_mitigations(
        project_data=PROJECT_DATA,
        assessment_data=ASSESSMENT_DATA,
        market_data=MARKET_DATA,
    )

    print("\nSTRATEGIC RECOMMENDATIONS")
    print(json.dumps(recommendations, indent=2, ensure_ascii=False))

    print("\nRISK MITIGATIONS")
    print(json.dumps(mitigations, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()